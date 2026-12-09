import sqlglot
from sqlglot import exp

from app.rbac import ROLE_PERMISSIONS, get_allowed_columns, has_table_access

MAX_LIMIT = 50

# security: precompute all schema table and column names to block alias shadowing
ALL_SCHEMA_IDENTIFIERS: set[str] = set()
for _role_tables in ROLE_PERMISSIONS.values():
    for _table_name, _cols in _role_tables.items():
        ALL_SCHEMA_IDENTIFIERS.add(_table_name.lower())
        ALL_SCHEMA_IDENTIFIERS.update(c.lower() for c in _cols)

SAFE_FUNCTIONS = {
    "SUM",
    "COUNT",
    "AVG",
    "MIN",
    "MAX",
    "COALESCE",
    "ROUND",
    "DATE_FORMAT",
}

FORBIDDEN_NODES = (
    exp.Union,
    exp.Subquery,
    exp.Into,
    exp.Command,
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.With,
    exp.CTE,
    exp.SetOperation,
    exp.HexString,
    exp.BitString,
    exp.Lock,
)

# security: strict positive allowlist of permitted MySQL AST nodes
ALLOWED_AST_NODES = (
    exp.Select,
    exp.From,
    exp.Column,
    exp.Table,
    exp.TableAlias,
    exp.Identifier,
    exp.Alias,
    exp.Literal,
    exp.Star,
    exp.Where,
    exp.Group,
    exp.Order,
    exp.Ordered,
    exp.Having,
    exp.Limit,
    exp.Join,
    exp.EQ,
    exp.NEQ,
    exp.GT,
    exp.GTE,
    exp.LT,
    exp.LTE,
    exp.And,
    exp.Or,
    exp.Not,
    exp.In,
    exp.Between,
    exp.Like,
    exp.ILike,
    exp.Is,
    exp.Null,
    exp.Boolean,
    exp.Paren,
    exp.Add,
    exp.Sub,
    exp.Mul,
    exp.Div,
    exp.Neg,
    exp.Distinct,
    exp.Count,
    exp.Sum,
    exp.Avg,
    exp.Min,
    exp.Max,
    exp.Coalesce,
    exp.Round,
    exp.TimeToStr,
    exp.TsOrDsToTimestamp,
)


class SQLValidationError(ValueError):
    """Raised when generated or supplied SQL fails AST security validation."""


def _has_comments(raw_sql: str, tree: exp.Expression) -> bool:
    if "--" in raw_sql or "/*" in raw_sql or "*/" in raw_sql or "#" in raw_sql:
        return True
    for node in tree.walk():
        if getattr(node, "comments", None):
            return True
    return False


def _is_in_post_select_clause(node: exp.Expression) -> bool:
    parent = node.parent
    while parent is not None:
        if isinstance(parent, (exp.Order, exp.Group, exp.Having)):
            return True
        if isinstance(parent, exp.Select):
            return False
        parent = parent.parent
    return False


def validate_and_rewrite_sql(raw_sql: str, role: str) -> str:
    if not raw_sql or not raw_sql.strip():
        raise SQLValidationError("Empty SQL query")

    if role not in ROLE_PERMISSIONS:
        raise SQLValidationError(f"Unknown role: {role}")

    if "--" in raw_sql or "/*" in raw_sql or "*/" in raw_sql or "#" in raw_sql:
        raise SQLValidationError("SQL comments are not allowed")

    try:
        parsed = sqlglot.parse(raw_sql, read="mysql")
    except sqlglot.errors.ParseError as exc:
        raise SQLValidationError(f"Invalid SQL syntax: {exc}") from exc

    if len(parsed) != 1 or parsed[0] is None:
        raise SQLValidationError("Only a single SQL statement is allowed")

    tree = parsed[0]
    if not isinstance(tree, exp.Select):
        raise SQLValidationError("Only SELECT statements are allowed")

    if _has_comments(raw_sql, tree):
        raise SQLValidationError("SQL comments are not allowed")

    # security: enforce strict positive AST allowlist (blocks unions, subqueries, DML/DDL, CTEs, hex literals, and non-allowlisted functions)
    for node in tree.walk():
        if node is not tree and isinstance(node, exp.Select):
            raise SQLValidationError("Nested SELECT statements are not allowed")
        if isinstance(node, FORBIDDEN_NODES):
            raise SQLValidationError(f"Forbidden SQL construct: {type(node).__name__}")
        if isinstance(node, exp.Star) and not isinstance(node.parent, exp.Count):
            raise SQLValidationError("Wildcard '*' selection is not allowed")
        if isinstance(node, exp.Anonymous):
            func_name = (node.name or "").upper()
            if func_name not in SAFE_FUNCTIONS:
                raise SQLValidationError(f"Disallowed SQL expression or function: {type(node).__name__}")
            continue
        if not isinstance(node, ALLOWED_AST_NODES):
            raise SQLValidationError(f"Disallowed SQL expression or function: {type(node).__name__}")

    # security: validate all referenced tables against role permissions and forbid schema qualifiers
    tables = list(tree.find_all(exp.Table))
    if not tables:
        raise SQLValidationError("Query must reference at least one allowed table")

    alias_map: dict[str, str] = {}
    for table in tables:
        if table.db or table.catalog:
            raise SQLValidationError("Cross-database or schema-qualified table references are forbidden")
        table_name = table.name
        if not has_table_access(role, table_name):
            raise SQLValidationError(f"Role '{role}' is not permitted to access table '{table_name}'")
        alias = table.alias_or_name
        alias_map[alias] = table_name
        alias_map[table_name] = table_name

    select_aliases: set[str] = set()
    for expr in tree.expressions:
        if isinstance(expr, exp.Alias) and expr.alias:
            # security: reject aliases that shadow any schema table or column name
            if expr.alias.lower() in ALL_SCHEMA_IDENTIFIERS:
                raise SQLValidationError(
                    f"SELECT alias '{expr.alias}' cannot match a schema table or column name"
                )
            select_aliases.add(expr.alias)

    # security: validate every column against allowed columns for the user's role
    for col in tree.find_all(exp.Column):
        if isinstance(col.this, exp.Star):
            raise SQLValidationError("Wildcard column selection is not allowed")
        col_name = col.name
        col_table = col.table
        if col_table:
            if col_table not in alias_map:
                raise SQLValidationError(f"Unknown table alias '{col_table}'")
            real_table = alias_map[col_table]
            if col_name not in get_allowed_columns(role, real_table):
                raise SQLValidationError(
                    f"Column '{col_name}' on table '{real_table}' is not permitted for role '{role}'"
                )
        else:
            if col_name in select_aliases and _is_in_post_select_clause(col):
                continue
            allowed_in_any = any(
                col_name in get_allowed_columns(role, t_name)
                for t_name in set(alias_map.values())
            )
            if not allowed_in_any:
                raise SQLValidationError(
                    f"Column '{col_name}' is not permitted for role '{role}'"
                )

    limit_node = tree.args.get("limit")
    if limit_node is None:
        tree.limit(MAX_LIMIT, copy=False)
    else:
        limit_expr = limit_node.expression
        if not isinstance(limit_expr, exp.Literal) or not limit_expr.is_int:
            raise SQLValidationError("LIMIT must be a positive integer literal")
        limit_val = int(limit_expr.this)
        if limit_val <= 0:
            raise SQLValidationError("LIMIT must be positive")
        if limit_val > MAX_LIMIT:
            limit_node.set("expression", exp.Literal.number(MAX_LIMIT))

    return tree.sql(dialect="mysql")

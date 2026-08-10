# ADR-0004：SQLite + Alembic 作为运行存储

- 状态：Accepted
- 日期：2026-08-10

## 背景

MVP 是单机、每日一次的运行形态，原文也以 SQLite 为主存储。为了可演进 Schema 并保留运行审计，不能使用 `create_all()` 作为正式迁移方式。

## 决策

- SQLite 作为 MVP 运行数据库，保存运行记录、后续的文章/Story/Fact/Report 与证据关系。
- 使用 Alembic 管理迁移，迁移脚本是 Schema 演进的唯一入口。
- 时间统一按 UTC 保存；SQLite 本地存储为 naive datetime，应用层通过 `UTCDateTime` 类型在读写时保持 UTC 时区语义。
- SQLite 启用 `foreign_keys=ON`、WAL、`busy_timeout=30000` 与 `synchronous=NORMAL`。

## 后果

- 优点：Schema 可评审、可回滚，开发与生产路径一致。
- 代价：SQLite 是部署约束而非领域约束；当写并发、多进程或容量成为实测瓶颈时，需新增 ADR 引入 PostgreSQL 等替代存储。

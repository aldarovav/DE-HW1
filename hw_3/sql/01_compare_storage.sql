-- VIEW вычисляет запрос при чтении. TABLE хранит результат dbt run.
SELECT table_name,table_type FROM information_schema.tables WHERE table_schema='dm';
CREATE MATERIALIZED VIEW IF NOT EXISTS dm.sales_daily_mv AS SELECT * FROM dm.sales_daily;
-- Материализованное представление обновляем отдельно.
REFRESH MATERIALIZED VIEW dm.sales_daily_mv;
SELECT order_date,channel,paid_orders,revenue FROM dm.sales_daily ORDER BY 1,2 LIMIT 10;

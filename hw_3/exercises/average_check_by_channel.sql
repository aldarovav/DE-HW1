SELECT
    channel,
    SUM(revenue)                                         AS revenue,
    SUM(paid_orders)::bigint                             AS paid_orders,
    ROUND(SUM(revenue) / NULLIF(SUM(paid_orders), 0), 2) AS average_check
FROM dm.sales_daily
WHERE order_date >= DATE '2026-11-01'
  AND order_date <  DATE '2026-12-01'
GROUP BY channel
ORDER BY channel;

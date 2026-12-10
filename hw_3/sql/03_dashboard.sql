-- Эти же расчёты используем в карточках BI.
SELECT sum(revenue) AS revenue,sum(paid_orders) AS paid_orders,
       round(sum(revenue)/nullif(sum(paid_orders),0),2) AS average_check FROM dm.sales_daily;
SELECT order_date,sum(revenue) AS revenue FROM dm.sales_daily GROUP BY order_date ORDER BY order_date;
SELECT channel,sum(revenue) AS revenue FROM dm.sales_daily GROUP BY channel ORDER BY revenue DESC;

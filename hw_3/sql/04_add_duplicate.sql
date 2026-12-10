-- Контролируемое нарушение только в учебной витрине. Вход ODS не меняем.
INSERT INTO dm.sales_daily SELECT * FROM dm.sales_daily ORDER BY order_date,channel LIMIT 1;

-- Ошибочный расчёт: сумма заказа повторяется для каждой его позиции.
SELECT sum(o.amount) AS incorrect_revenue
FROM ods.orders o JOIN ods.order_items i ON o.order_id=i.order_id WHERE o.status='paid';
-- Верный расчёт: одна строка на заказ. DISTINCT(amount) не является исправлением!
SELECT sum(amount) AS correct_revenue FROM ods.orders WHERE status='paid';
SELECT sum(amount) AS detail_revenue FROM dm.order_detail WHERE status='paid';

"""Готовим Superset под витрину dm.cbr_daily: подключение, dataset, метрики, дашборд."""
import json
import os
from urllib.parse import quote_plus

from superset.app import create_app
from superset import db, security_manager

TITLE = "Курсы ЦБ РФ — базовый дашборд"
SLUG = "hw3-cbr"
METRICS = [
    ("avg_value", "Средний курс, ₽", "AVG(value)", ",.4f"),
    ("max_value", "Максимальный курс, ₽", "MAX(value)", ",.4f"),
    ("min_value", "Минимальный курс, ₽", "MIN(value)", ",.4f"),
    ("currencies", "Валют в срезе", "COUNT(DISTINCT currency_code)", ",.0f"),
    ("days", "Дней в срезе", "COUNT(DISTINCT record_date)", ",.0f"),
]


def main():
    app = create_app()
    with app.app_context():
        from superset.models.core import Database
        from superset.connectors.sqla.models import SqlaTable, SqlMetric
        from superset.models.slice import Slice
        from superset.models.dashboard import Dashboard
        admin = security_manager.find_user(username=os.environ.get("SUPERSET_ADMIN_USERNAME", "teacher"))
        if not admin:
            raise RuntimeError("Сначала выполните docker compose run --rm superset-init")
        existing = db.session.query(Dashboard).filter_by(slug=SLUG).one_or_none()
        if existing:
            print(f"Дашборд уже существует: /superset/dashboard/{SLUG}/ (id={existing.id})")
            return

        database = db.session.query(Database).filter_by(database_name="HW3 — ЦБ").one_or_none()
        if database is None:
            database = Database(database_name="HW3 — ЦБ", expose_in_sqllab=True)
            database.sqlalchemy_uri = (
                "postgresql+psycopg2://bi_reader:bi_password@postgres:5432/"
                + quote_plus(os.environ.get("POSTGRES_DB", "marketing"))
            )
            db.session.add(database)
            db.session.flush()

        dataset = db.session.query(SqlaTable).filter_by(database_id=database.id,
            schema="dm", table_name="cbr_daily").one_or_none()
        if dataset is None:
            dataset = SqlaTable(database=database, schema="dm", table_name="cbr_daily",
                owners=[admin], main_dttm_col="record_date")
            db.session.add(dataset)
            db.session.flush()
        dataset.fetch_metadata()
        dataset.main_dttm_col = "record_date"
        dataset.description = "Гранулярность: день × валюта. Курс приведён к 1 единице валюты. Средний чек не применим."
        for name, label, expression, fmt in METRICS:
            metric = next((m for m in dataset.metrics if m.metric_name == name), None)
            if metric is None:
                metric = SqlMetric(metric_name=name, table=dataset)
                db.session.add(metric)
            metric.verbose_name = label
            metric.expression = expression
            metric.d3format = fmt
        db.session.flush()

        common = {"datasource": f"{dataset.id}__table", "time_range": "No filter",
            "granularity_sqla": "record_date", "adhoc_filters": [], "row_limit": 1000}
        specs = [
            ("Средний курс, ₽", "big_number_total", {"metric": "avg_value", "y_axis_format": ",.4f"}),
            ("Максимальный курс, ₽", "big_number_total", {"metric": "max_value", "y_axis_format": ",.4f"}),
            ("Минимальный курс, ₽", "big_number_total", {"metric": "min_value", "y_axis_format": ",.4f"}),
            ("Курс USD по дням", "echarts_timeseries_line", {"metrics": ["avg_value"],
                "x_axis": "record_date", "time_grain_sqla": "P1D",
                "adhoc_filters": [{"clause": "WHERE", "comparator": "USD", "expressionType": "SIMPLE",
                    "operator": "==", "subject": "currency_code"}],
                "y_axis_format": ",.4f", "x_axis_title": "Дата", "y_axis_title": "Курс, ₽"}),
            ("Топ-5 валют по курсу", "echarts_timeseries_bar", {"metrics": ["avg_value"],
                "x_axis": "currency_code", "groupby": [], "order_desc": True,
                "row_limit": 5, "y_axis_format": ",.4f", "x_axis_title": "Валюта", "y_axis_title": "Курс, ₽"}),
        ]
        charts = []
        for name, kind, options in specs:
            chart = db.session.query(Slice).filter_by(slice_name=name,
                datasource_id=dataset.id, datasource_type="table").first()
            if chart is None:
                chart = Slice(slice_name=name, datasource_id=dataset.id,
                    datasource_type="table", owners=[admin])
                db.session.add(chart)
            chart.viz_type = kind
            chart.description = "HW3: источник dm.cbr_daily."
            chart.params = json.dumps({**common, "viz_type": kind, **options}, ensure_ascii=False)
            db.session.flush()
            charts.append(chart)

        positions = {
            "DASHBOARD_VERSION_KEY": "v2",
            "ROOT_ID": {"id": "ROOT_ID", "type": "ROOT", "children": ["GRID_ID"]},
            "GRID_ID": {"id": "GRID_ID", "type": "GRID", "children": ["ROW-1", "ROW-2"], "parents": ["ROOT_ID"]},
            "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": TITLE}},
        }
        for row, row_charts in [(1, charts[:3]), (2, charts[3:])]:
            row_id = f"ROW-{row}"
            ids = [f"CHART-{c.id}" for c in row_charts]
            positions[row_id] = {"id": row_id, "type": "ROW", "children": ids,
                "parents": ["ROOT_ID", "GRID_ID"], "meta": {"background": "BACKGROUND_TRANSPARENT"}}
            for chart, chart_id in zip(row_charts, ids):
                positions[chart_id] = {"id": chart_id, "type": "CHART", "children": [],
                    "parents": ["ROOT_ID", "GRID_ID", row_id], "meta": {
                        "chartId": chart.id, "sliceName": chart.slice_name,
                        "uuid": str(chart.uuid), "width": 4 if row == 1 else 6,
                        "height": 22 if row == 1 else 50}}
        scope = {"rootPath": ["ROOT_ID"], "excluded": []}
        filters = [
            {"id": "NATIVE_FILTER-currency", "name": "Валюта", "filterType": "filter_select",
                "targets": [{"datasetId": dataset.id, "column": {"name": "currency_code"}}],
                "scope": scope, "cascadeParentIds": [], "controlValues": {
                    "multiSelect": False, "enableEmptyFilter": False,
                    "defaultToFirstItem": False, "searchAllOptions": False},
                "defaultDataMask": {"extraFormData": {}, "filterState": {}, "ownState": {}},
                "type": "NATIVE_FILTER"},
        ]
        dashboard = Dashboard(dashboard_title=TITLE, slug=SLUG, published=True,
            owners=[admin], slices=charts, position_json=json.dumps(positions, ensure_ascii=False),
            json_metadata=json.dumps({"native_filter_configuration": filters,
                "color_scheme": "supersetColors", "refresh_frequency": 0}, ensure_ascii=False))
        db.session.add(dashboard)
        db.session.commit()
        print(f"ГОТОВО: /superset/dashboard/{SLUG}/; dataset={dataset.id}; 5 графиков и 1 фильтр")

if __name__ == "__main__":
    main()

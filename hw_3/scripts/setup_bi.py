"""HW3: Superset-дашборд под dm.cbr_daily (курсы ЦБ РФ, сопоставимые метрики)."""
import json
import os
from urllib.parse import quote_plus

from superset.app import create_app
from superset import db, security_manager

TITLE = "Курсы ЦБ РФ — аналитика"
SLUG = "hw3-cbr"
DEFAULT_CCY = "USD"

# Метрики — только по одной валюте (KPI) или сопоставимые между валютами (%).
METRICS = [
    ("avg_value", "Средний курс, ₽", "AVG(value)", ",.4f"),
    ("max_value", "Максимальный курс, ₽", "MAX(value)", ",.4f"),
    ("min_value", "Минимальный курс, ₽", "MIN(value)", ",.4f"),
    ("avg_change_pct", "Среднее изменение за день, %", "AVG(change_pct)", ",.2f"),
    ("max_change_pct", "Максимальное изменение за день, %", "MAX(change_pct)", ",.2f"),
    ("max_volatility_30d", "Макс. волатильность 30д", "MAX(volatility_30d)", ",.4f"),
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
        dataset.description = ("Гранулярность: день × валюта. Курс в рублях за nominal единиц валюты "
                               "(как публикует ЦБ). KPI «Средний/Макс/Мин курс» — только для "
                               "выбранной валюты (фильтр «Валюта»). Сравнение валют — по change_pct.")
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

        ccy_filter = [{"clause": "WHERE", "comparator": DEFAULT_CCY, "expressionType": "SIMPLE",
                       "operator": "==", "subject": "currency_code"}]

        # KPI — только для выбранной валюты (по умолчанию USD, фильтр сверху).
        kpi_specs = [
            ("Средний курс USD за период, ₽", {"metric": "avg_value", "y_axis_format": ",.4f"},
             [{"clause": "WHERE", "comparator": DEFAULT_CCY, "expressionType": "SIMPLE",
               "operator": "==", "subject": "currency_code"}]),
            ("Максимальный курс USD, ₽", {"metric": "max_value", "y_axis_format": ",.4f"},
             [{"clause": "WHERE", "comparator": DEFAULT_CCY, "expressionType": "SIMPLE",
               "operator": "==", "subject": "currency_code"}]),
            ("Минимальный курс USD, ₽", {"metric": "min_value", "y_axis_format": ",.4f"},
             [{"clause": "WHERE", "comparator": DEFAULT_CCY, "expressionType": "SIMPLE",
               "operator": "==", "subject": "currency_code"}]),
        ]
        charts = []
        for name, options, adhoc in kpi_specs:
            chart = db.session.query(Slice).filter_by(slice_name=name,
                datasource_id=dataset.id, datasource_type="table").first()
            if chart is None:
                chart = Slice(slice_name=name, datasource_id=dataset.id,
                    datasource_type="table", owners=[admin])
                db.session.add(chart)
            chart.viz_type = "big_number_total"
            chart.description = "HW3: dm.cbr_daily, KPI по выбранной валюте (default USD)."
            chart.params = json.dumps({**common, "viz_type": "big_number_total",
                **options, "adhoc_filters": adhoc}, ensure_ascii=False)
            db.session.flush()
            charts.append(chart)

        # Динамика курса по дням — линия по выбранной валюте.
        line = db.session.query(Slice).filter_by(slice_name="Курс USD по дням",
            datasource_id=dataset.id, datasource_type="table").first()
        if line is None:
            line = Slice(slice_name="Курс USD по дням", datasource_id=dataset.id,
                datasource_type="table", owners=[admin])
            db.session.add(line)
        line.viz_type = "echarts_timeseries_line"
        line.description = "HW3: динамика курса USD по дням."
        line.params = json.dumps({**common, "viz_type": "echarts_timeseries_line",
            "metrics": ["avg_value"], "x_axis": "record_date", "time_grain_sqla": "P1D",
            "groupby": [], "adhoc_filters": ccy_filter,
            "y_axis_format": ",.4f", "x_axis_title": "Дата", "y_axis_title": "Курс, ₽"},
            ensure_ascii=False)
        db.session.flush()
        charts.append(line)

        # Топ-5 валют по изменению за день, % — сопоставимо между валютами.
        top_change = db.session.query(Slice).filter_by(slice_name="Топ-5 валют по изменению за день, %",
            datasource_id=dataset.id, datasource_type="table").first()
        if top_change is None:
            top_change = Slice(slice_name="Топ-5 валют по изменению за день, %",
                datasource_id=dataset.id, datasource_type="table", owners=[admin])
            db.session.add(top_change)
        top_change.viz_type = "echarts_timeseries_bar"
        top_change.description = "HW3: топ-5 валют по change_pct (сопоставимо, не абсолютный курс)."
        top_change.params = json.dumps({**common, "viz_type": "echarts_timeseries_bar",
            "metrics": ["max_change_pct"], "x_axis": "currency_code", "groupby": [],
            "adhoc_filters": [], "order_desc": True, "row_limit": 5,
            "y_axis_format": ",.2f", "x_axis_title": "Валюта",
            "y_axis_title": "Изменение за день, %"}, ensure_ascii=False)
        db.session.flush()
        charts.append(top_change)

        # Топ-5 валют по волатильности 30д — сопоставимо (stddev, та же размерность).
        top_vol = db.session.query(Slice).filter_by(slice_name="Топ-5 валют по волатильности 30д",
            datasource_id=dataset.id, datasource_type="table").first()
        if top_vol is None:
            top_vol = Slice(slice_name="Топ-5 валют по волатильности 30д",
                datasource_id=dataset.id, datasource_type="table", owners=[admin])
            db.session.add(top_vol)
        top_vol.viz_type = "echarts_timeseries_bar"
        top_vol.description = "HW3: топ-5 валют по volatility_30d."
        top_vol.params = json.dumps({**common, "viz_type": "echarts_timeseries_bar",
            "metrics": ["max_volatility_30d"], "x_axis": "currency_code", "groupby": [],
            "adhoc_filters": [], "order_desc": True, "row_limit": 5,
            "y_axis_format": ",.4f", "x_axis_title": "Валюта",
            "y_axis_title": "Волатильность (stddev), ₽"}, ensure_ascii=False)
        db.session.flush()
        charts.append(top_vol)

        # Раскладка: 3 KPI сверху, 3 графика ниже.
        positions = {
            "DASHBOARD_VERSION_KEY": "v2",
            "ROOT_ID": {"id": "ROOT_ID", "type": "ROOT", "children": ["GRID_ID"]},
            "GRID_ID": {"id": "GRID_ID", "type": "GRID", "children": ["ROW-1", "ROW-2"], "parents": ["ROOT_ID"]},
            "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": TITLE}},
        }
        row1 = charts[:3]
        row2 = charts[3:]
        for row_num, row_charts, width, height in [(1, row1, 4, 22), (2, row2, 4, 50)]:
            row_id = f"ROW-{row_num}"
            ids = [f"CHART-{c.id}" for c in row_charts]
            positions[row_id] = {"id": row_id, "type": "ROW", "children": ids,
                "parents": ["ROOT_ID", "GRID_ID"], "meta": {"background": "BACKGROUND_TRANSPARENT"}}
            for chart, chart_id in zip(row_charts, ids):
                positions[chart_id] = {"id": chart_id, "type": "CHART", "children": [],
                    "parents": ["ROOT_ID", "GRID_ID", row_id], "meta": {
                        "chartId": chart.id, "sliceName": chart.slice_name,
                        "uuid": str(chart.uuid), "width": width, "height": height}}
        scope = {"rootPath": ["ROOT_ID"], "excluded": []}
        filters = [
            {"id": "NATIVE_FILTER-currency", "name": "Валюта", "filterType": "filter_select",
                "targets": [{"datasetId": dataset.id, "column": {"name": "currency_code"}}],
                "scope": scope, "cascadeParentIds": [], "controlValues": {
                    "multiSelect": False, "enableEmptyFilter": False,
                    "defaultToFirstItem": True, "searchAllOptions": False},
                "defaultDataMask": {"extraFormData": {"filters": [{"col": "currency_code",
                    "op": "IN", "val": [DEFAULT_CCY]}]},
                    "filterState": {"value": [DEFAULT_CCY]}, "ownState": {}},
                "type": "NATIVE_FILTER"},
        ]
        dashboard = Dashboard(dashboard_title=TITLE, slug=SLUG, published=True,
            owners=[admin], slices=charts, position_json=json.dumps(positions, ensure_ascii=False),
            json_metadata=json.dumps({"native_filter_configuration": filters,
                "color_scheme": "supersetColors", "refresh_frequency": 0}, ensure_ascii=False))
        db.session.add(dashboard)
        db.session.commit()
        print(f"ГОТОВО: /superset/dashboard/{SLUG}/; dataset={dataset.id}; 3 KPI + 3 графика + фильтр «Валюта» (default USD)")

if __name__ == "__main__":
    main()

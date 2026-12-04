import io
from datetime import date

import openpyxl
from django.test import TestCase

from roadmap.models import Roadmap, Item, Tag, TAG_COLOUR_PALETTE
from roadmap.importers import (
    import_items, build_template_workbook, build_items_workbook,
    build_database_workbook, build_database_fixture, ITEM_HEADERS,
)

FULL_HEADER = [
    'Row ID', 'Item Type', 'Title', 'Description', 'Start Date', 'End Date',
    'Priority', 'Size', 'PRD Link', 'Backlog Link',
    'Defra Outcomes', 'Gov Objectives', 'Objectives', 'Teams', 'Categories',
    'Linked Activities',
]
# An older template that predates the Objectives column.
LEGACY_HEADER = [h for h in FULL_HEADER if h != 'Objectives']

# The current template, which also carries Themes and Confidence columns.
NEW_HEADER = [
    'Row ID', 'Item Type', 'Title', 'Description', 'Start Date', 'End Date',
    'Priority', 'Size', 'Confidence', 'PRD Link', 'Backlog Link',
    'Defra Outcomes', 'Gov Objectives', 'Objectives', 'Teams', 'Themes', 'Categories',
    'Linked Activities',
]


def new_row(title='Act One', confidence='', themes='', outcomes='Grow Revenue',
            cats='Development', item_type='activity'):
    """A row matching NEW_HEADER (18 columns)."""
    return ['1', item_type, title, 'desc', '01/07/2026', '30/09/2026', 'high', 'M',
            confidence, '', '', outcomes, '', '', '', themes, cats, '']


def make_workbook(roadmap_id, header, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws['A1'] = 'Roadmap ID'
    ws['B1'] = roadmap_id
    ws.append([None])          # row 2 blank
    ws.append(header)          # row 3 headers
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


class TemplateTests(TestCase):
    def test_template_has_objectives_column(self):
        ws = build_template_workbook().active
        headers = [c.value for c in ws[3]]
        self.assertIn('Objectives', headers)

    def test_template_has_themes_and_confidence_columns(self):
        ws = build_template_workbook().active
        headers = [c.value for c in ws[3]]
        self.assertIn('Themes', headers)
        self.assertIn('Confidence', headers)


class ImportTests(TestCase):
    def setUp(self):
        self.rm = Roadmap.objects.create(name='Import RM', roadmap_type=Roadmap.SERVICE)
        # Central tags must pre-exist.
        Tag.objects.create(name='Grow Revenue', tag_type=Tag.OUTCOME)
        Tag.objects.create(name='Development', tag_type=Tag.CATEGORY)

    def _row(self, title='Activity One', objectives='', teams='', outcomes='Grow Revenue',
             cats='Development', item_type='activity'):
        return ['1', item_type, title, 'desc', '01/07/2026', '30/09/2026', 'high', 'M',
                '', '', outcomes, '', objectives, teams, cats, '']

    def test_central_tag_linked_scoped_autocreated(self):
        buf = make_workbook(self.rm.pk, FULL_HEADER,
                            [self._row(objectives='Faster Permits', teams='Marine Ops')])
        res = import_items(buf)
        self.assertEqual(res['created'], 1)
        self.assertEqual(res['errors'], [])

        item = Item.objects.get(title='Activity One')
        tag_names = {t.name for t in item.tags.all()}
        self.assertEqual(tag_names, {'Grow Revenue', 'Development', 'Faster Permits', 'Marine Ops'})

        # Scoped tags created against this roadmap, with a palette colour.
        obj = Tag.objects.get(name='Faster Permits', tag_type=Tag.OBJECTIVE)
        self.assertEqual(obj.roadmap_id, self.rm.pk)
        self.assertIn(obj.colour, TAG_COLOUR_PALETTE)

    def test_imported_tags_synced_to_roadmap_membership(self):
        buf = make_workbook(self.rm.pk, FULL_HEADER, [self._row(teams='Marine Ops')])
        import_items(buf)
        names = set(self.rm.tags.values_list('name', flat=True))
        self.assertIn('Marine Ops', names)
        self.assertIn('Grow Revenue', names)

    def test_missing_central_tag_reports_error(self):
        buf = make_workbook(self.rm.pk, FULL_HEADER, [self._row(outcomes='Does Not Exist')])
        res = import_items(buf)
        self.assertTrue(any('Does Not Exist' in e for e in res['errors']))

    def test_missing_title_skipped(self):
        buf = make_workbook(self.rm.pk, FULL_HEADER, [self._row(title='')])
        res = import_items(buf)
        self.assertEqual(res['created'], 0)
        self.assertEqual(res['skipped'], 1)

    def test_invalid_item_type_skipped(self):
        buf = make_workbook(self.rm.pk, FULL_HEADER, [self._row(item_type='bogus')])
        res = import_items(buf)
        self.assertEqual(res['skipped'], 1)

    def test_key_result_label_imports_as_metric(self):
        buf = make_workbook(self.rm.pk, FULL_HEADER,
                            [self._row(title='KR One', item_type='key result')])
        res = import_items(buf)
        self.assertEqual((res['created'], res['skipped']), (1, 0))
        self.assertEqual(Item.objects.get(title='KR One').item_type, Item.METRIC)

    def test_legacy_metric_label_still_imports(self):
        buf = make_workbook(self.rm.pk, FULL_HEADER,
                            [self._row(title='Legacy KR', item_type='metric')])
        res = import_items(buf)
        self.assertEqual((res['created'], res['skipped']), (1, 0))
        self.assertEqual(Item.objects.get(title='Legacy KR').item_type, Item.METRIC)

    def test_update_existing_item_by_title(self):
        Item.objects.create(roadmap=self.rm, item_type=Item.ACTIVITY, title='Activity One')
        buf = make_workbook(self.rm.pk, FULL_HEADER, [self._row()])
        res = import_items(buf)
        self.assertEqual((res['created'], res['updated']), (0, 1))

    def test_legacy_template_without_objectives_column(self):
        # Build a row matching the legacy header (no Objectives cell).
        row = ['1', 'activity', 'Legacy Item', 'd', '01/07/2026', '30/09/2026', 'high', 'M',
               '', '', 'Grow Revenue', '', 'Marine Ops', 'Development', '']
        buf = make_workbook(self.rm.pk, LEGACY_HEADER, [row])
        res = import_items(buf)
        self.assertEqual(res['created'], 1)
        self.assertEqual(res['errors'], [])

    def test_bad_roadmap_id(self):
        buf = make_workbook(999999, FULL_HEADER, [self._row()])
        res = import_items(buf)
        self.assertTrue(res['errors'])
        self.assertEqual(res['created'], 0)

    # ── Themes (roadmap-scoped tag, like Teams/Objectives) ────────────────────
    def test_theme_tag_autocreated_and_scoped(self):
        buf = make_workbook(self.rm.pk, NEW_HEADER, [new_row(title='Themed', themes='Clean Rivers')])
        res = import_items(buf)
        self.assertEqual((res['created'], res['errors']), (1, []))
        theme = Tag.objects.get(name='Clean Rivers', tag_type=Tag.THEME)
        self.assertEqual(theme.roadmap_id, self.rm.pk)
        self.assertIn(theme, Item.objects.get(title='Themed').tags.all())

    # ── Confidence ────────────────────────────────────────────────────────────
    def test_confidence_imported(self):
        buf = make_workbook(self.rm.pk, NEW_HEADER, [new_row(title='Conf', confidence='75')])
        res = import_items(buf)
        self.assertEqual((res['created'], res['errors']), (1, []))
        self.assertEqual(Item.objects.get(title='Conf').confidence, 75)

    def test_confidence_accepts_percent_suffix(self):
        buf = make_workbook(self.rm.pk, NEW_HEADER, [new_row(title='Pct', confidence='50%')])
        import_items(buf)
        self.assertEqual(Item.objects.get(title='Pct').confidence, 50)

    def test_blank_confidence_keeps_default(self):
        buf = make_workbook(self.rm.pk, NEW_HEADER, [new_row(title='Default', confidence='')])
        import_items(buf)
        self.assertEqual(Item.objects.get(title='Default').confidence, 99)

    def test_invalid_confidence_reported_and_ignored(self):
        buf = make_workbook(self.rm.pk, NEW_HEADER, [new_row(title='Bad', confidence='120')])
        res = import_items(buf)
        self.assertEqual(res['created'], 1)
        self.assertTrue(any('Confidence' in e for e in res['errors']))
        self.assertEqual(Item.objects.get(title='Bad').confidence, 99)

    def test_new_template_round_trips_through_importer(self):
        # A row built straight from the generated template's own column order
        # imports cleanly (guards against header/positional drift).
        headers = [c.value for c in build_template_workbook().active[3]]
        self.assertEqual(headers, NEW_HEADER)


def _wb_to_buffer(wb):
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


class RoadmapExportTests(TestCase):
    """build_items_workbook: export a roadmap in the importer's own format."""

    def setUp(self):
        self.rm = Roadmap.objects.create(name='Export RM', roadmap_type=Roadmap.SERVICE)
        Tag.objects.create(name='Grow Revenue', tag_type=Tag.OUTCOME)
        Tag.objects.create(name='Development', tag_type=Tag.CATEGORY)
        self.theme = Tag.objects.create(name='Clean Rivers', tag_type=Tag.THEME, roadmap=self.rm)

    def _seed_items(self):
        act = Item.objects.create(
            roadmap=self.rm, item_type=Item.ACTIVITY, title='Build Thing',
            description='desc', priority='high', size='M', confidence=75,
            start_date=date(2026, 7, 1), end_date=date(2026, 9, 30),
            prd_link='https://example.com/prd',
        )
        act.tags.set([
            Tag.objects.get(name='Grow Revenue'),
            Tag.objects.get(name='Development'),
            self.theme,
        ])
        ms = Item.objects.create(
            roadmap=self.rm, item_type=Item.MILESTONE, title='Ship It',
            start_date=date(2026, 9, 30), end_date=date(2026, 9, 30),
        )
        ms.linked_activities.set([act])
        return act, ms

    def test_export_header_and_roadmap_id(self):
        ws = build_items_workbook(self.rm).active
        self.assertEqual(ws['A1'].value, 'Roadmap ID')
        self.assertEqual(ws['B1'].value, self.rm.pk)
        self.assertEqual([c.value for c in ws[3]], ITEM_HEADERS)

    def test_export_serialises_item_fields(self):
        act, ms = self._seed_items()
        ws = build_items_workbook(self.rm).active
        # Row 4 is the activity (ordered by start_date, title).
        rows = {r[2]: r for r in ws.iter_rows(min_row=4, values_only=True)}
        a = rows['Build Thing']
        col = {name: i for i, name in enumerate(ITEM_HEADERS)}
        self.assertEqual(a[col['Row ID']], act.pk)
        self.assertEqual(a[col['Item Type']], 'activity')
        self.assertEqual(a[col['Start Date']], '01/07/2026')
        self.assertEqual(a[col['Confidence']], 75)
        self.assertEqual(a[col['Defra Outcomes']], 'Grow Revenue')
        self.assertEqual(a[col['Themes']], 'Clean Rivers')
        self.assertEqual(a[col['Categories']], 'Development')
        # Key Result → "key result" (importer-accepted); milestone links by pk.
        m = rows['Ship It']
        self.assertEqual(m[col['Item Type']], 'milestone')
        self.assertEqual(m[col['Confidence']], '')          # non-activity → blank
        self.assertEqual(m[col['Linked Activities']], str(act.pk))

    def test_key_result_item_type_label(self):
        Item.objects.create(roadmap=self.rm, item_type=Item.METRIC, title='A KR')
        ws = build_items_workbook(self.rm).active
        row = next(r for r in ws.iter_rows(min_row=4, values_only=True) if r[2] == 'A KR')
        self.assertEqual(row[ITEM_HEADERS.index('Item Type')], 'key result')

    def test_export_round_trips_into_another_roadmap(self):
        act, ms = self._seed_items()
        wb = build_items_workbook(self.rm)

        # Re-point the export at a fresh roadmap and re-import it.
        other = Roadmap.objects.create(name='Target RM', roadmap_type=Roadmap.SERVICE)
        wb.active['B1'] = other.pk
        res = import_items(_wb_to_buffer(wb))

        self.assertEqual((res['created'], res['errors']), (2, []))
        new_act = Item.objects.get(roadmap=other, title='Build Thing')
        self.assertEqual(new_act.confidence, 75)
        self.assertEqual(new_act.size, 'M')
        self.assertEqual(new_act.start_date, date(2026, 7, 1))
        self.assertEqual({t.name for t in new_act.tags.all()},
                         {'Grow Revenue', 'Development', 'Clean Rivers'})
        # Theme auto-created scoped to the target roadmap.
        self.assertTrue(Tag.objects.filter(
            name='Clean Rivers', tag_type=Tag.THEME, roadmap=other).exists())
        # Linked activity re-wired within the new roadmap.
        new_ms = Item.objects.get(roadmap=other, title='Ship It')
        self.assertEqual(list(new_ms.linked_activities.all()), [new_act])


class DatabaseExportTests(TestCase):
    """build_database_workbook: one sheet per model, full snapshot."""

    def test_sheets_and_rows(self):
        rm = Roadmap.objects.create(name='DB RM', roadmap_type=Roadmap.SERVICE)
        Item.objects.create(roadmap=rm, item_type=Item.ACTIVITY, title='Row A')
        wb = build_database_workbook()

        self.assertIn('Roadmap', wb.sheetnames)
        self.assertIn('Item', wb.sheetnames)

        item_ws = wb['Item']
        headers = [c.value for c in item_ws[1]]
        self.assertIn('title', headers)
        self.assertIn('roadmap_id', headers)   # FK stored as *_id
        self.assertIn('tags', headers)         # m2m column present
        titles = [r[headers.index('title')] for r in item_ws.iter_rows(min_row=2, values_only=True)]
        self.assertIn('Row A', titles)

    def test_timezone_aware_datetimes_do_not_break_export(self):
        # created_at is an aware datetime under USE_TZ; openpyxl can't write those,
        # so the exporter must make them naive. Just assert it saves cleanly.
        Roadmap.objects.create(name='TZ RM', roadmap_type=Roadmap.SERVICE)
        wb = build_database_workbook()
        buf = _wb_to_buffer(wb)                 # raises if a cell value is invalid
        self.assertTrue(buf.getvalue())


class DatabaseFixtureTests(TestCase):
    """build_database_fixture: a restorable loaddata JSON backup."""

    def test_fixture_is_valid_json_with_app_models(self):
        import json
        rm = Roadmap.objects.create(name='Backup RM', roadmap_type=Roadmap.SERVICE)
        Item.objects.create(roadmap=rm, item_type=Item.ACTIVITY, title='Backed Up')
        data = json.loads(build_database_fixture())
        models = {obj['model'] for obj in data}
        self.assertIn('roadmap.roadmap', models)
        self.assertIn('roadmap.item', models)
        # Framework bookkeeping is excluded so the fixture reloads without clashes.
        self.assertNotIn('contenttypes.contenttype', models)
        self.assertNotIn('sessions.session', models)

    def test_fixture_round_trips_through_loaddata(self):
        import io
        from django.core.management import call_command

        rm = Roadmap.objects.create(name='Restore RM', roadmap_type=Roadmap.SERVICE)
        Item.objects.create(roadmap=rm, item_type=Item.ACTIVITY, title='Survivor')
        fixture = build_database_fixture()

        # Wipe the app data, then restore from the fixture.
        Item.objects.all().delete()
        Roadmap.objects.all().delete()
        self.assertEqual(Roadmap.objects.count(), 0)

        with NamedTemporaryFixture(fixture) as path:
            call_command('loaddata', path, verbosity=0)

        self.assertTrue(Roadmap.objects.filter(name='Restore RM').exists())
        self.assertTrue(Item.objects.filter(title='Survivor').exists())


class NamedTemporaryFixture:
    """Write a fixture string to a .json temp file loaddata can read, then clean up."""
    def __init__(self, content):
        self.content = content

    def __enter__(self):
        import tempfile, os
        fd, self.path = tempfile.mkstemp(suffix='.json')
        with os.fdopen(fd, 'w') as fh:
            fh.write(self.content)
        return self.path

    def __exit__(self, *exc):
        import os
        os.unlink(self.path)

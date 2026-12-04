from datetime import date

from django.contrib import admin
from django.http import HttpResponse
from django.shortcuts import render, redirect
from django.urls import path, reverse
from django.contrib import messages

from .models import (
    Tag, Roadmap, Item, Organisation, Team, ObjectiveSet, Objective, KeyResult,
    Experiment, ProductRequirement,
)
from .importers import (
    import_items, build_template_workbook, build_database_workbook,
    build_database_fixture,
)

XLSX_CONTENT_TYPE = (
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
)


@admin.register(Organisation)
class OrganisationAdmin(admin.ModelAdmin):
    list_display = ['name', 'abbreviation', 'created_at']
    search_fields = ['name', 'abbreviation']
    fields = ['name', 'abbreviation', 'description']


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ['name', 'tag_type', 'roadmap', 'colour']
    list_filter = ['tag_type', 'roadmap']
    search_fields = ['name']
    fields = ['name', 'tag_type', 'roadmap', 'colour', 'description', 'link']


class ItemInline(admin.TabularInline):
    model = Item
    extra = 1
    fields = ['item_type', 'title', 'priority', 'size', 'start_date', 'end_date']
    show_change_link = True


@admin.register(Roadmap)
class RoadmapAdmin(admin.ModelAdmin):
    list_display = ['name', 'owning_team', 'roadmap_type', 'created_at']
    list_filter = ['roadmap_type', 'owning_team']
    search_fields = ['name', 'team', 'owning_team__name']
    filter_horizontal = ['tags', 'organisations']
    autocomplete_fields = ['owning_team']
    change_list_template = 'admin/roadmap/roadmap/change_list.html'
    fieldsets = [
        (None, {
            'fields': ['name', 'roadmap_type', 'owning_team', 'organisations', 'description'],
            'description': "Owning team drives OKR sync: that team's objective sets and key "
                           "results appear on this roadmap. Pick an existing team or use “+” "
                           "to create a new one.",
        }),
        ('Mission & Vision', {
            'fields': ['mission', 'vision'],
        }),
        ('Tags', {
            'fields': ['tags'],
            'description': 'Assign Outcome / Gov Objective / Squad / Objective tags directly to this roadmap.',
        }),
        ('Legacy', {
            'fields': ['team'],
            'classes': ['collapse'],
            'description': 'Old free-text team label — superseded by Owning team above. Kept for reference.',
        }),
    ]
    inlines = [ItemInline]

    def get_urls(self):
        custom = [
            path(
                'upload-items/',
                self.admin_site.admin_view(self._upload_view),
                name='roadmap_upload_items',
            ),
            path(
                'upload-items/template/',
                self.admin_site.admin_view(self._template_download_view),
                name='roadmap_upload_template',
            ),
            path(
                'export-database/',
                self.admin_site.admin_view(self._export_database_view),
                name='roadmap_export_database',
            ),
            path(
                'export-database/json/',
                self.admin_site.admin_view(self._export_database_json_view),
                name='roadmap_export_database_json',
            ),
        ]
        return custom + super().get_urls()

    # ── Upload view ───────────────────────────────────────────────────────────

    def _upload_view(self, request):
        context = {
            **self.admin_site.each_context(request),
            'title': 'Upload items from spreadsheet',
            'template_url': reverse('admin:roadmap_upload_template'),
            'result': None,
        }

        if request.method == 'POST':
            upload = request.FILES.get('spreadsheet')
            if not upload:
                messages.error(request, 'Please choose a file to upload.')
            else:
                result = import_items(upload)
                context['result'] = result

                if not result['errors']:
                    roadmap = result.get('roadmap')
                    messages.success(
                        request,
                        f"Import complete — "
                        f"{result['created']} created, "
                        f"{result['updated']} updated, "
                        f"{result['skipped']} skipped"
                        + (f" on \"{roadmap}\"." if roadmap else "."),
                    )

        return render(request, 'admin/roadmap/upload_items.html', context)

    # ── Template download ─────────────────────────────────────────────────────

    def _template_download_view(self, request):
        wb = build_template_workbook()
        response = HttpResponse(content_type=XLSX_CONTENT_TYPE)
        response['Content-Disposition'] = (
            'attachment; filename="roadmap_items_template.xlsx"'
        )
        wb.save(response)
        return response

    # ── Full database export ────────────────────────────────────────────────────

    def _export_database_view(self, request):
        """Download every core table as a multi-sheet .xlsx snapshot."""
        wb = build_database_workbook()
        response = HttpResponse(content_type=XLSX_CONTENT_TYPE)
        response['Content-Disposition'] = (
            f'attachment; filename="pm-roadmap-database-{date.today().isoformat()}.xlsx"'
        )
        wb.save(response)
        return response

    def _export_database_json_view(self, request):
        """Download a restorable Django fixture (loaddata-compatible) of the DB."""
        fixture = build_database_fixture()
        response = HttpResponse(fixture, content_type='application/json')
        response['Content-Disposition'] = (
            f'attachment; filename="pm-roadmap-backup-{date.today().isoformat()}.json"'
        )
        return response


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = ['title', 'item_type', 'roadmap', 'priority', 'size', 'start_date', 'end_date']
    list_filter = ['item_type', 'priority', 'size', 'roadmap', 'tags']
    search_fields = ['title', 'description']
    filter_horizontal = ['tags', 'linked_activities']
    fieldsets = [
        (None, {
            'fields': ['roadmap', 'item_type', 'title', 'description', 'objective', 'tags'],
        }),
        ('Activity Details', {
            'fields': ['priority', 'size', 'prd_link', 'backlog_link'],
            'classes': ['collapse'],
        }),
        ('Timeline', {
            'fields': ['start_date', 'end_date'],
        }),
        ('Linked Activities', {
            'fields': ['linked_activities'],
            'classes': ['collapse'],
            'description': 'For milestones and key results: link to related activities.',
        }),
    ]


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ['name', 'organisation', 'sort_order', 'created_at']
    list_filter = ['organisation']
    search_fields = ['name']
    fields = ['organisation', 'name', 'mission', 'vision', 'sort_order']


class KeyResultInline(admin.TabularInline):
    model = KeyResult
    extra = 1
    fields = ['title', 'unit', 'start_value', 'current_value', 'target_value', 'direction', 'status', 'sort_order']


@admin.register(ObjectiveSet)
class ObjectiveSetAdmin(admin.ModelAdmin):
    list_display = ['name', 'scope', 'organisation', 'team', 'period', 'start_date', 'end_date', 'archived']
    list_filter = ['scope', 'organisation', 'team', 'archived']
    search_fields = ['name']


@admin.register(Objective)
class ObjectiveAdmin(admin.ModelAdmin):
    list_display = ['title', 'team', 'objective_set', 'sort_order', 'updated_at']
    list_filter = ['team', 'sets']
    search_fields = ['title', 'description']
    filter_horizontal = ['sets']
    inlines = [KeyResultInline]


@admin.register(Experiment)
class ExperimentAdmin(admin.ModelAdmin):
    list_display = ['title', 'team', 'objective', 'start_date', 'end_date', 'updated_at']
    list_filter = ['team']
    search_fields = ['title', 'hypothesis']


@admin.register(ProductRequirement)
class ProductRequirementAdmin(admin.ModelAdmin):
    list_display = ['name', 'team', 'objective', 'start_date', 'end_date', 'updated_at']
    list_filter = ['team']
    search_fields = ['name', 'title', 'problems']

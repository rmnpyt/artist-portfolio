from django.contrib import messages
from django_summernote.widgets import SummernoteWidget
from .richtext import sanitize
from .admin_status import TranslationStatusAdminMixin, coverage_for
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_http_methods

from .providers import LANGUAGES, TranslationError
from .services import (
    approve_draft, editor_rows, generate_draft, save_draft, set_source_language,
    withdraw_approval,
)


class TranslationAdminMixin(TranslationStatusAdminMixin):
    """Attach a protected translation workspace to the existing editorial admin."""

    def _translation_url_name(self):
        return f"{self.model._meta.app_label}_{self.model._meta.model_name}_translations"

    def get_urls(self):
        return [
            path("<path:object_id>/translations/", self.admin_site.admin_view(self.translation_workspace),
                 name=self._translation_url_name()),
        ] + super().get_urls()

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        # A new editorial record can be reviewed before it becomes public.
        if any(f.name == "is_published" for f in self.model._meta.fields):
            initial.setdefault("is_published", False)
        return initial

    def get_readonly_fields(self, request, obj=None):
        fields = tuple(super().get_readonly_fields(request, obj))
        if obj and self.has_change_permission(request, obj):
            return fields + ("translation_workspace_link",)
        return fields

    def translation_workspace_link(self, obj):
        url = reverse(f"{self.admin_site.name}:{self._translation_url_name()}", args=[obj.pk])
        return format_html('<a class="button" href="{}">Manage translations</a>', url)
    translation_workspace_link.short_description = "Translations"

    @method_decorator(require_http_methods(["GET", "POST"]))
    def translation_workspace(self, request, object_id):
        obj = self.get_object(request, object_id)
        if obj is None:
            raise Http404
        if not self.has_change_permission(request, obj):
            raise PermissionDenied

        if request.method == "POST":
            field = request.POST.get("field", "")
            lang = request.POST.get("language", "")
            action = request.POST.get("action", "")
            fingerprint = request.POST.get("fingerprint", "")
            version = request.POST.get("version", "")
            try:
                if action == "source":
                    set_source_language(obj, field, lang, request.POST.get("text_hash", ""))
                    message = "Source language saved."
                elif action == "generate":
                    generate_draft(obj, field, lang, fingerprint, version,
                                   overwrite=request.POST.get("overwrite") == "yes")
                    message = "Generated a draft. Review and approve it before publication."
                elif action == "save":
                    save_draft(obj, field, lang, request.POST.get("draft", ""), fingerprint, version)
                    message = "Draft saved. The published translation is unchanged."
                elif action == "approve":
                    # Prevent accidental approval when unsaved textarea changes exist.
                    current = next((t for row in editor_rows(obj) if row["field"] == field
                                    for t in row["targets"] if t["language"] == lang), None)
                    if current and current["row"] and request.POST.get("draft", "").replace("\r\n", "\n") != current["row"].draft.replace("\r\n", "\n"):
                        raise TranslationError("Save your edited draft before approving.")
                    approve_draft(obj, field, lang, fingerprint, version)
                    message = "Translation approved for public display."
                elif action == "withdraw":
                    withdraw_approval(obj, field, lang, fingerprint, version)
                    message = "Approval withdrawn; draft retained."
                else:
                    raise TranslationError("Unknown translation action.")
            except TranslationError as exc:
                self.message_user(request, str(exc), level=messages.ERROR)
            else:
                self.message_user(request, message, level=messages.SUCCESS)
            return redirect(request.path)

        rows = editor_rows(obj)
        for item in rows:
            if not item["rich"]:
                continue
            item["source_preview"] = sanitize(item["text"])
            for target in item["targets"]:
                # The same iframe-based WYSIWYG used by the original admin.
                # No raw HTML/codeview or new media uploads in translation editors.
                widget = SummernoteWidget(attrs={"summernote": {
                    "width": "100%", "height": "280",
                    "toolbar": [
                        ["style", ["style"]],
                        ["font", ["bold", "italic", "underline", "clear"]],
                        ["para", ["ul", "ol", "paragraph"]],
                        ["insert", ["link"]],
                        ["view", ["fullscreen"]],
                    ],
                    "disableDragAndDrop": True,
                }})
                row = target["row"]
                target["editor"] = widget.render("draft", sanitize(row.draft) if row else "", attrs={
                    "id": f"draft-{item['field']}-{target['language']}",
                    "lang": target["language"],
                    "dir": "rtl" if target["language"] == "fa" else "ltr",
                    "data-translation-editor": "true",
                })
        context = {
            **self.admin_site.each_context(request),
            "title": f"Translations: {obj}",
            "opts": self.model._meta,
            "original": obj,
            "change_url": reverse(f"{self.admin_site.name}:{self.model._meta.app_label}_{self.model._meta.model_name}_change",
                                  args=[obj.pk]),
            "rows": rows,
            "coverage": coverage_for([obj])[obj.pk],
            "changelist_url": reverse(f"{self.admin_site.name}:{self.model._meta.app_label}_{self.model._meta.model_name}_changelist"),
            "languages": LANGUAGES,
        }
        return TemplateResponse(request, "admin/translations/workspace.html", context)

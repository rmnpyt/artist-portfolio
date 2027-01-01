from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse
from portfolio.models import ArtWorkSeries
from .admin_status import coverage_for
from .models import FieldTranslation
from .services import set_source_language, save_draft, source_hash, approve_draft, version


class TranslationAdminStatusTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("coverage-admin", password="local")
        self.client.force_login(self.admin)
        self.url = reverse("admin:portfolio_artworkseries_changelist")
        self.one = ArtWorkSeries.objects.create(title="Portrait", description="", is_published=False)
        self.two = ArtWorkSeries.objects.create(title="Landscape", description="", is_published=False)
        self.three = ArtWorkSeries.objects.create(title="Drawing", description="", is_published=False)

    def draft(self, obj, lang, value):
        text = obj.title
        set_source_language(obj, "title", "en", source_hash("",text))
        return save_draft(obj,"title",lang,value,source_hash("en",text),"")

    def approve(self, obj, row):
        return approve_draft(obj,"title",row.language,source_hash("en",obj.title),version(row))

    def review(self, objects):
        return self.client.post(self.url, {
            "action":"review_translation_drafts", "_selected_action":[obj.pk for obj in objects],
            "index":"0", "select_across":"0",
        })

    def confirm(self, response, **extra):
        data = {
            "action":"review_translation_drafts",
            "_selected_action": response.context_data["selected"],
            "translation_batch_token":response.context_data["token"],
            "confirm_translation_batch":"yes",
            "select_across":"0",
        }
        data.update(extra)
        return self.client.post(self.url,data,follow=True)

    def test_coverage_accounts_for_source_empty_missing_review_stale_and_revisions(self):
        fr = self.draft(self.one,"fr","Portrait français")
        self.approve(self.one,fr)
        self.approve(self.one,self.draft(self.one,"fa","پرتره"))
        self.draft(self.two,"fr","Paysage")
        old = self.draft(self.three,"fr","Dessin")
        self.three.title = "Drawings"
        self.three.save()
        with self.assertNumQueries(2):
            states=coverage_for([self.one,self.two,self.three])
        self.assertEqual(states[self.one.pk].approved,2)
        self.assertTrue(states[self.one.pk].complete)
        self.assertEqual(states[self.one.pk].languages,{"fr":1,"en":1,"fa":1})
        self.assertEqual(states[self.two.pk].review,1)
        self.assertEqual(states[self.two.pk].missing,1)
        self.assertEqual(states[self.three.pk].stale,1)
        row=FieldTranslation.objects.get(pk=fr.pk)
        save_draft(self.one,"title","fr","Portrait révisé",source_hash("en",self.one.title),version(row))
        self.assertEqual(coverage_for([self.one])[self.one.pk].review,1)

    def test_changelist_indicators_and_filters(self):
        self.approve(self.one,self.draft(self.one,"fr","Portrait français"))
        self.approve(self.one,self.draft(self.one,"fa","پرتره"))
        self.draft(self.two,"fr","Paysage")
        self.draft(self.three,"fr","Dessin")
        self.three.title="Drawings"
        self.three.save()
        response=self.client.get(self.url)
        self.assertContains(response,"2/2 approved")
        self.assertContains(response,"FR 1/1")
        self.assertContains(response,"translation status")
        for status,expected in (("complete",{self.one.pk}),("review",{self.two.pk}),("stale",{self.three.pk}),("missing",{self.two.pk,self.three.pk})):
            response=self.client.get(self.url,{"translation_status":status})
            self.assertEqual(response.status_code,200)
            self.assertEqual({o.pk for o in response.context_data["cl"].result_list},expected)

    def test_review_confirmation_approves_only_eligible_saved_drafts(self):
        self.draft(self.one,"fr","Portrait français")
        self.draft(self.two,"fa","منظره")
        self.draft(self.three,"fr","Dessin")
        self.three.title="Drawings"
        self.three.save()
        response=self.review([self.one,self.two,self.three])
        self.assertEqual(response.status_code,200)
        self.assertContains(response,"Portrait français")
        self.assertContains(response,"منظره")
        self.assertNotContains(response,"Dessin")
        self.assertEqual(response.context_data["draft_count"],2)
        self.assertFalse(FieldTranslation.objects.exclude(approved="").exists())
        self.confirm(response,confirm_translation_batch="")
        self.assertFalse(FieldTranslation.objects.exclude(approved="").exists())
        self.confirm(response)
        self.assertEqual(FieldTranslation.objects.exclude(approved="").count(),2)
        self.one.refresh_from_db()
        self.two.refresh_from_db()
        self.assertFalse(self.one.is_published)
        self.assertFalse(self.two.is_published)

    def test_changed_draft_rolls_back_entire_batch_and_tampering_rejected(self):
        self.draft(self.one,"fr","Portrait français")
        row=self.draft(self.two,"fr","Paysage")
        response=self.review([self.one,self.two])
        token=response.context_data["token"]
        self.confirm(response,translation_batch_token=token+"tampered")
        self.assertFalse(FieldTranslation.objects.exclude(approved="").exists())
        save_draft(self.two,"title","fr","Paysage modifié",source_hash("en",self.two.title),version(row))
        self.confirm(response)
        self.assertFalse(FieldTranslation.objects.exclude(approved="").exists())

    def test_workspace_has_saved_preview_and_review_link(self):
        self.draft(self.one,"fr","Portrait français")
        response=self.client.get(reverse("admin:portfolio_artworkseries_translations",args=[self.one.pk]))
        self.assertContains(response,"Translation coverage")
        self.assertContains(response,"Preview saved draft")
        self.assertContains(response,"Review 1 saved draft")

    def test_bulk_review_csrf_and_permissions(self):
        self.draft(self.one,"fr","Portrait français")
        response=self.review([self.one])
        csrf=Client(enforce_csrf_checks=True)
        csrf.force_login(self.admin)
        self.assertEqual(csrf.post(self.url,{"action":"review_translation_drafts","_selected_action":[self.one.pk],"translation_batch_token":response.context_data["token"],"confirm_translation_batch":"yes"}).status_code,403)
        staff=get_user_model().objects.create_user("read-only",password="local",is_staff=True)
        from django.contrib.auth.models import Permission
        staff.user_permissions.add(Permission.objects.get(codename="view_artworkseries"))
        self.client.force_login(staff)
        self.confirm(response)
        self.assertFalse(FieldTranslation.objects.exclude(approved="").exists())

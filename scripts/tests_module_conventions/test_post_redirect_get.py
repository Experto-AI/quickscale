"""Control cases for the post-redirect-get rule (Module Conventions rule 53)."""

from __future__ import annotations

from scripts import check_module_conventions as checker
from scripts.tests_module_conventions._support import (
    _golden_module,
    _violations,
    _with_files,
)


def _module_with_views(source: str):
    return _with_files(_golden_module(), views=source)


def test_golden_module_passes() -> None:
    assert _violations(checker.rule_53_post_redirect, _golden_module()) == []


def test_redirect_after_a_saved_post_is_accepted() -> None:
    module = _module_with_views(
        "from django.http import HttpResponseRedirect\n"
        "from django.views import View\n\n\n"
        "class SaveView(View):\n"
        "    def post(self, request):\n"
        "        request.object.save()\n"
        "        return HttpResponseRedirect('/demo/done/')\n"
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_direct_render_after_a_saved_post_is_rejected() -> None:
    module = _module_with_views(
        "from django.shortcuts import render\n"
        "from django.views import View\n\n\n"
        "class SaveView(View):\n"
        "    def post(self, request):\n"
        "        request.object.save()\n"
        "        return render(request, 'demo/done.html', {})\n"
    )
    violations = _violations(checker.rule_53_post_redirect, module)
    assert len(violations) == 1
    assert "SaveView.post renders a page directly" in violations[0]


def test_error_status_render_is_retained() -> None:
    module = _module_with_views(
        "from django.http import HttpResponseRedirect\n"
        "from django.views.generic import FormView\n\n\n"
        "class EditView(FormView):\n"
        "    def post(self, request):\n"
        "        if not request.POST.get('name'):\n"
        "            return self.render_to_response({}, status=422)\n"
        "        request.object.save()\n"
        "        return HttpResponseRedirect('/demo/done/')\n"
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_form_valid_redirect_with_form_invalid_refusal_is_accepted() -> None:
    module = _module_with_views(
        "from django.core.exceptions import ValidationError\n"
        "from django.http import HttpResponseRedirect\n"
        "from django.views.generic import FormView\n\n\n"
        "class EditView(FormView):\n"
        "    def form_valid(self, form):\n"
        "        try:\n"
        "            form.save()\n"
        "        except ValidationError as error:\n"
        "            form.add_error(None, error)\n"
        "            return self.form_invalid(form)\n"
        "        return HttpResponseRedirect('/demo/done/')\n"
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_redirect_helper_is_accepted() -> None:
    module = _module_with_views(
        "from django.http import HttpResponseRedirect\n"
        "from django.views import View\n\n\n"
        "def _redirect_after_post(url):\n"
        "    return HttpResponseRedirect(url, status=303)\n\n\n"
        "class SaveView(View):\n"
        "    def post(self, request):\n"
        "        request.object.save()\n"
        "        return _redirect_after_post('/demo/done/')\n"
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_error_render_helper_with_status_is_accepted() -> None:
    module = _module_with_views(
        "from django.shortcuts import redirect\n"
        "from django.views import View\n\n\n"
        "class SaveView(View):\n"
        "    def _error_response(self):\n"
        "        return self.render_to_response({}, status=400)\n\n"
        "    def post(self, request):\n"
        "        if not request.POST.get('name'):\n"
        "            return self._error_response()\n"
        "        request.object.save()\n"
        "        return redirect('/demo/done/')\n"
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_render_helper_without_status_is_rejected() -> None:
    module = _module_with_views(
        "from django.views import View\n\n\n"
        "class SaveView(View):\n"
        "    def _done_response(self):\n"
        "        return self.render_to_response({})\n\n"
        "    def post(self, request):\n"
        "        request.object.save()\n"
        "        return self._done_response()\n"
    )
    violations = _violations(checker.rule_53_post_redirect, module)
    assert len(violations) == 1
    assert "SaveView.post renders a page directly" in violations[0]


def test_drf_post_is_outside_the_rule() -> None:
    module = _module_with_views(
        "from rest_framework.response import Response\n"
        "from rest_framework.views import APIView\n\n\n"
        "class SaveView(APIView):\n"
        "    def post(self, request):\n"
        "        request.object.save()\n"
        "        return Response({'ok': True}, status=201)\n"
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_positional_error_status_render_is_accepted() -> None:
    module = _module_with_views(
        "from django.shortcuts import render\n"
        "from django.views import View\n\n\n"
        "class SaveView(View):\n"
        "    def post(self, request):\n"
        "        request.object.save()\n"
        "        return render(request, 'demo/error.html', {}, None, 422)\n"
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_positional_success_status_render_is_rejected() -> None:
    module = _module_with_views(
        "from django.shortcuts import render\n"
        "from django.views import View\n\n\n"
        "class SaveView(View):\n"
        "    def post(self, request):\n"
        "        request.object.save()\n"
        "        return render(request, 'demo/done.html', {}, None, 200)\n"
    )
    violations = _violations(checker.rule_53_post_redirect, module)
    assert len(violations) == 1
    assert "SaveView.post renders a page directly" in violations[0]


def test_template_response_positional_error_status_is_accepted() -> None:
    module = _module_with_views(
        "from django.template.response import TemplateResponse\n"
        "from django.views import View\n\n\n"
        "class SaveView(View):\n"
        "    def post(self, request):\n"
        "        request.object.save()\n"
        "        return TemplateResponse(request, 'demo/error.html', {}, None, 422)\n"
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_cross_file_aliased_render_helper_is_rejected() -> None:
    module = _with_files(
        _golden_module(),
        views=(
            "from django.views import View\n\n"
            "from ._responses import render_done as done\n\n\n"
            "class SaveView(View):\n"
            "    def post(self, request):\n"
            "        request.object.save()\n"
            "        return done(request)\n"
        ),
        **{
            "_responses.py": (
                "from django.shortcuts import render\n\n\n"
                "def render_done(request):\n"
                "    return render(request, 'demo/done.html', {})\n"
            )
        },
    )
    violations = _violations(checker.rule_53_post_redirect, module)
    assert len(violations) == 1
    assert "SaveView.post renders a page directly" in violations[0]


def test_cross_file_aliased_redirect_helper_is_accepted() -> None:
    module = _with_files(
        _golden_module(),
        views=(
            "from django.views import View\n\n"
            "from ._responses import redirect_done as done\n\n\n"
            "class SaveView(View):\n"
            "    def post(self, request):\n"
            "        request.object.save()\n"
            "        return done(request)\n"
        ),
        **{
            "_responses.py": (
                "from django.http import HttpResponseRedirect\n\n\n"
                "def redirect_done(request):\n"
                "    return HttpResponseRedirect('/demo/done/')\n"
            )
        },
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_external_helper_name_collision_is_not_flagged() -> None:
    module = _with_files(
        _golden_module(),
        views=(
            "from django.views import View\n\n"
            "from elsewhere.helpers import done\n\n\n"
            "class SaveView(View):\n"
            "    def post(self, request):\n"
            "        request.object.save()\n"
            "        return done(request)\n"
        ),
        **{
            "_responses.py": (
                "from django.shortcuts import render\n\n\n"
                "def done(request):\n"
                "    return render(request, 'demo/done.html', {})\n"
            )
        },
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_super_render_to_response_is_rejected() -> None:
    module = _module_with_views(
        "from django.views.generic import FormView\n\n\n"
        "class EditView(FormView):\n"
        "    def post(self, request):\n"
        "        request.object.save()\n"
        "        return super().render_to_response({})\n"
    )
    violations = _violations(checker.rule_53_post_redirect, module)
    assert len(violations) == 1
    assert "EditView.post renders a page directly" in violations[0]


def test_super_render_to_response_with_error_status_is_accepted() -> None:
    module = _module_with_views(
        "from django.views.generic import FormView\n\n\n"
        "class EditView(FormView):\n"
        "    def post(self, request):\n"
        "        if not request.POST.get('name'):\n"
        "            return super().render_to_response({}, status=400)\n"
        "        request.object.save()\n"
        "        return super().form_valid(request.POST)\n"
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_assigned_render_returned_is_rejected() -> None:
    module = _module_with_views(
        "from django.shortcuts import render\n"
        "from django.views import View\n\n\n"
        "class SaveView(View):\n"
        "    def post(self, request):\n"
        "        request.object.save()\n"
        "        response = render(request, 'demo/done.html', {})\n"
        "        return response\n"
    )
    violations = _violations(checker.rule_53_post_redirect, module)
    assert len(violations) == 1
    assert "SaveView.post renders a page directly" in violations[0]


def test_assigned_redirect_returned_is_accepted() -> None:
    module = _module_with_views(
        "from django.http import HttpResponseRedirect\n"
        "from django.views import View\n\n\n"
        "class SaveView(View):\n"
        "    def post(self, request):\n"
        "        request.object.save()\n"
        "        response = HttpResponseRedirect('/demo/done/', status=303)\n"
        "        response.set_signed_cookie('receipt', 'abc')\n"
        "        return response\n"
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_same_package_absolute_render_helper_is_rejected() -> None:
    module = _with_files(
        _golden_module(),
        views=(
            "from django.views import View\n\n"
            "from quickscale_modules_demo._responses import render_done as done\n\n\n"
            "class SaveView(View):\n"
            "    def post(self, request):\n"
            "        request.object.save()\n"
            "        return done(request)\n"
        ),
        **{
            "_responses.py": (
                "from django.shortcuts import render\n\n\n"
                "def render_done(request):\n"
                "    return render(request, 'demo/done.html', {})\n"
            )
        },
    )
    violations = _violations(checker.rule_53_post_redirect, module)
    assert len(violations) == 1
    assert "SaveView.post renders a page directly" in violations[0]


def test_external_absolute_suffix_collision_is_not_flagged() -> None:
    module = _with_files(
        _golden_module(),
        views=(
            "from django.views import View\n\n"
            "from elsewhere._responses import done\n\n\n"
            "class SaveView(View):\n"
            "    def post(self, request):\n"
            "        request.object.save()\n"
            "        return done(request)\n"
        ),
        **{
            "_responses.py": (
                "from django.shortcuts import render\n\n\n"
                "def done(request):\n"
                "    return render(request, 'demo/done.html', {})\n"
            )
        },
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_assigned_render_overwritten_by_redirect_is_accepted() -> None:
    module = _module_with_views(
        "from django.http import HttpResponseRedirect\n"
        "from django.shortcuts import render\n"
        "from django.views import View\n\n\n"
        "class SaveView(View):\n"
        "    def post(self, request):\n"
        "        request.object.save()\n"
        "        response = render(request, 'demo/done.html', {})\n"
        "        response = HttpResponseRedirect('/demo/done/')\n"
        "        return response\n"
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_namespace_render_helper_is_rejected() -> None:
    module = _with_files(
        _golden_module(),
        views=(
            "from django.views import View\n\n"
            "from . import _responses\n\n\n"
            "class SaveView(View):\n"
            "    def post(self, request):\n"
            "        request.object.save()\n"
            "        return _responses.done(request)\n"
        ),
        **{
            "_responses.py": (
                "from django.shortcuts import render\n\n\n"
                "def done(request):\n"
                "    return render(request, 'demo/done.html', {})\n"
            )
        },
    )
    violations = _violations(checker.rule_53_post_redirect, module)
    assert len(violations) == 1
    assert "SaveView.post renders a page directly" in violations[0]


def test_namespace_redirect_helper_is_accepted() -> None:
    module = _with_files(
        _golden_module(),
        views=(
            "from django.views import View\n\n"
            "from quickscale_modules_demo import _responses\n\n\n"
            "class SaveView(View):\n"
            "    def post(self, request):\n"
            "        request.object.save()\n"
            "        return _responses.done(request)\n"
        ),
        **{
            "_responses.py": (
                "from django.http import HttpResponseRedirect\n\n\n"
                "def done(request):\n"
                "    return HttpResponseRedirect('/demo/done/')\n"
            )
        },
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_namespace_error_helper_is_accepted() -> None:
    module = _with_files(
        _golden_module(),
        views=(
            "from django.views import View\n\n"
            "from . import _responses\n\n\n"
            "class SaveView(View):\n"
            "    def post(self, request):\n"
            "        if not request.POST.get('name'):\n"
            "            return _responses.error(request)\n"
            "        request.object.save()\n"
            "        return _responses.done(request)\n"
        ),
        **{
            "_responses.py": (
                "from django.http import HttpResponseRedirect\n"
                "from django.shortcuts import render\n\n\n"
                "def done(request):\n"
                "    return HttpResponseRedirect('/demo/done/')\n\n\n"
                "def error(request):\n"
                "    return render(request, 'demo/error.html', {}, status=400)\n"
            )
        },
    )
    assert _violations(checker.rule_53_post_redirect, module) == []


def test_admin_surface_is_outside_the_rule() -> None:
    module = _with_files(
        _golden_module(),
        **{
            "admin.py": (
                "from django.shortcuts import render\n"
                "from django.views import View\n\n\n"
                "class AdminToolView(View):\n"
                "    def post(self, request):\n"
                "        return render(request, 'admin/tool.html', {})\n"
            )
        },
    )
    assert _violations(checker.rule_53_post_redirect, module) == []

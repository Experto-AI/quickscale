"""Control cases for the webhooks module-convention rules."""

from __future__ import annotations

from scripts import check_module_conventions as checker
from scripts.tests_module_conventions._support import (
    _golden_module,
    _violations,
    _webhook_module,
    _with_files,
)


def test_webhook_with_statement_return_control() -> None:
    broken = _webhook_module(
        "import hmac\n"
        "from contextlib import nullcontext\n\n\n"
        "def handle(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        with nullcontext():\n"
        "            return body\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_false_else_return_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        if False:\n"
        "            pass\n"
        "        else:\n"
        "            return body\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_true_pass_guard_still_verifies() -> None:
    good = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        if True:\n"
        "            pass\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert _violations(checker.rule_26_webhooks, good) == []


def test_webhook_return_before_guard_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    return body\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_swallowed_guard_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    try:\n"
        "        if not hmac.compare_digest(signature, 'expected'):\n"
        "            raise ValueError('bad signature')\n"
        "    except ValueError:\n"
        "        pass\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_loop_else_return_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        for _ in []:\n"
        "            pass\n"
        "        else:\n"
        "            return body\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_finally_return_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        try:\n"
        "            pass\n"
        "        finally:\n"
        "            return body\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_true_return_before_guard_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    if True:\n"
        "        return body\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_unreachable_handler_raise_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    try:\n"
        "        if not hmac.compare_digest(signature, 'expected'):\n"
        "            raise ValueError('bad signature')\n"
        "    except ValueError:\n"
        "        if False:\n"
        "            raise\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_with_before_guard_control() -> None:
    broken = _webhook_module(
        "import hmac\n"
        "from contextlib import nullcontext\n\n\n"
        "def handle(*, body, signature):\n"
        "    with nullcontext():\n"
        "        return body\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_unreachable_helper_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    return body\n"
        "    _verify(body=body, signature=signature)\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_finally_override_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    try:\n"
        "        if not hmac.compare_digest(signature, 'expected'):\n"
        "            raise ValueError('bad signature')\n"
        "    finally:\n"
        "        return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_optional_guard_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    if signature == 'expected':\n"
        "        if not hmac.compare_digest(signature, 'expected'):\n"
        "            raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_conditional_return_before_guard_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    if signature != 'expected':\n"
        "        return body\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_conditional_return_before_helper_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    if signature != 'expected':\n"
        "        return body\n"
        "    _verify(body=body, signature=signature)\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_short_circuit_helper_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n\n\n"
        "def handle(*, body, signature):\n"
        "    return body or _verify(body=body, signature=signature)\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_ignored_sentinel_helper_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        return False\n"
        "    return True\n\n\n"
        "def handle(*, body, signature):\n"
        "    _verify(body=body, signature=signature)\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_nested_sentinel_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        if True:\n"
        "            return False\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    _verify(body=body, signature=signature)\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_match_sentinel_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        match signature:\n"
        "            case _:\n"
        "                return False\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    _verify(body=body, signature=signature)\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_early_sentinel_helper_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if signature != 'expected':\n"
        "        return False\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    _verify(body=body, signature=signature)\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_assert_only_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    assert hmac.compare_digest(signature, 'expected')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_early_return_view_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            "path('', views.IndexView.as_view(), name='index')",
            "path('webhooks/vendor/', views.IndexView.as_view(), name='vendor_webhook')",
        ),
        views=(
            "from rest_framework.views import APIView\n"
            "from quickscale_modules_demo.services import handle\n\n\n"
            "class IndexView(APIView):\n"
            "    authentication_classes = []\n"
            "    permission_classes = []\n"
            "    throttle_classes = []\n\n"
            "    def post(self, request):\n"
            "        return request.body\n"
            "        result = handle(\n"
            "            body=request.body,\n"
            "            signature=request.headers.get('X-Signature', ''),\n"
            "        )\n"
            "        return Response({'status': 'accepted', 'duplicate': result.duplicate})\n"
        ),
    )
    assert any(
        "services.py function" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_conditional_bypass_view_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            "path('', views.IndexView.as_view(), name='index')",
            "path('webhooks/vendor/', views.IndexView.as_view(), name='vendor_webhook')",
        ),
        views=(
            "from rest_framework.views import APIView\n"
            "from quickscale_modules_demo.services import handle\n\n\n"
            "class IndexView(APIView):\n"
            "    authentication_classes = []\n"
            "    permission_classes = []\n"
            "    throttle_classes = []\n\n"
            "    def post(self, request):\n"
            "        if request.headers.get('X-Signature'):\n"
            "            result = handle(\n"
            "                body=request.body,\n"
            "                signature=request.headers.get('X-Signature', ''),\n"
            "            )\n"
            "        return Response({'status': 'accepted'})\n"
        ),
    )
    assert any(
        "services.py function" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_signature_unused_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    if not hmac.compare_digest(body, b'x'):\n"
        "        raise ValueError('bad body')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_conditional_accepting_return_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            "path('', views.IndexView.as_view(), name='index')",
            "path('webhooks/vendor/', views.IndexView.as_view(), name='vendor_webhook')",
        ),
        views=(
            "from rest_framework.views import APIView\n"
            "from quickscale_modules_demo.services import handle\n\n\n"
            "class IndexView(APIView):\n"
            "    authentication_classes = []\n"
            "    permission_classes = []\n"
            "    throttle_classes = []\n\n"
            "    def post(self, request):\n"
            "        if not request.headers.get('X-Signature'):\n"
            "            return request.body\n"
            "        return handle(\n"
            "            body=request.body,\n"
            "            signature=request.headers.get('X-Signature', ''),\n"
            "        )\n"
        ),
    )
    assert any(
        "services.py function" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_constant_signature_propagation_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    _verify(body=body, signature='expected')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_signature_wrong_argument_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    _verify(body=signature, signature='expected')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_unused_signature_parameter_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature, backup_signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    _verify(body=body, signature='expected', backup_signature=signature)\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_entry_alternate_parameter_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature, backup_signature='expected'):\n"
        "    if not hmac.compare_digest(backup_signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_overwritten_signature_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    signature = 'expected'\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    _verify(body=body, signature=signature)\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_entry_overwrite_before_helper_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    signature = 'expected'\n"
        "    _verify(body=body, signature=signature)\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_compound_overwrite_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    if True:\n"
        "        signature = 'expected'\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_compound_overwrite_before_helper_control() -> None:
    broken = _webhook_module(
        "import hmac\n"
        "from contextlib import nullcontext\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    with nullcontext():\n"
        "        signature = 'expected'\n"
        "    _verify(body=body, signature=signature)\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_nonconstant_overwrite_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature, flag=False):\n"
        "    if flag:\n"
        "        signature = 'expected'\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_short_circuit_return_view_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        urls=module.files["urls.py"].replace(
            "path('', views.IndexView.as_view(), name='index')",
            "path('webhooks/vendor/', views.IndexView.as_view(), name='vendor_webhook')",
        ),
        views=(
            "from rest_framework.views import APIView\n"
            "from quickscale_modules_demo.services import handle\n\n\n"
            "class IndexView(APIView):\n"
            "    authentication_classes = []\n"
            "    permission_classes = []\n"
            "    throttle_classes = []\n\n"
            "    def post(self, request):\n"
            "        return request.body or handle(\n"
            "            body=request.body,\n"
            "            signature=request.headers.get('X-Signature', ''),\n"
            "        )\n"
        ),
    )
    assert any(
        "services.py function" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_with_before_helper_control() -> None:
    broken = _webhook_module(
        "import hmac\n"
        "from contextlib import nullcontext\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    with nullcontext():\n"
        "        return body\n"
        "    _verify(body=body, signature=signature)\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_true_return_before_helper_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    if True:\n"
        "        return body\n"
        "    _verify(body=body, signature=signature)\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_finally_helper_override_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    try:\n"
        "        _verify(body=body, signature=signature)\n"
        "    finally:\n"
        "        return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_optional_helper_control() -> None:
    broken = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n\n\n"
        "def handle(*, body, signature):\n"
        "    if signature == 'expected':\n"
        "        _verify(body=body, signature=signature)\n"
        "    return body\n"
    )
    assert any(
        "does not verify a signature" in violation
        for violation in _violations(checker.rule_26_webhooks, broken)
    )


def test_webhook_returned_helper_is_credited() -> None:
    good = _webhook_module(
        "import hmac\n\n\n"
        "def _verify(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, 'expected'):\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n\n\n"
        "def handle(*, body, signature):\n"
        "    return _verify(body=body, signature=signature)\n"
    )
    assert _violations(checker.rule_26_webhooks, good) == []


def _webhook_route_module(*patterns: str, views: str, services: str):
    module = _golden_module()
    rendered = ",\n    ".join(patterns)
    urls = module.files["urls.py"].replace(
        "urlpatterns = [path('', views.IndexView.as_view(), name='index')]",
        f"urlpatterns = [\n    {rendered}\n]",
    )
    return _with_files(module, urls=urls, views=views, **{"services.py": services})


def test_webhook_route_and_view_guard_controls() -> None:
    """Every mounted webhook route and its view guards stay rejected."""
    partial_view = (
        "from rest_framework.views import APIView\n"
        "from quickscale_modules_demo.services import handle\n\n\n"
        "class IndexView(APIView):\n"
        "    authentication_classes = []\n"
        "    permission_classes = []\n\n"
        "    def post(self, request):\n"
        "        return handle(data=request.data, signature=request.headers.get('X-Sig', ''))\n"
    )
    no_post_view = (
        "from quickscale_modules_demo.services import handle\n\n\n"
        "class IndexView:\n"
        "    authentication_classes = []\n"
    )
    compare_raise = (
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    if not hmac.compare_digest(signature, _expected(body)):\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    routes = _webhook_route_module(
        "path('webhooks/vendor/', name='vendor_webhook')",
        "path('webhooks/bare/', views.IndexView, name='bare_webhook')",
        "path('webhooks/bad/', views.IndexView['x'].as_view(), name='bad_webhook')",
        "path('webhooks/vendor/', views.IndexView.as_view(), name='vendor_webhook')",
        "path('inbound/retry/', views.IndexView.as_view(), name='retry_webhook')",
        views=partial_view,
        services=compare_raise,
    )
    assert _violations(checker.rule_26_webhooks, routes) == [
        "rule 26: demo: webhook route 'webhooks/vendor/' has no view",
        "rule 26: demo: webhook route 'webhooks/bare/' does not mount an "
        "APIView.as_view() callable",
        "rule 26: demo: webhook route 'webhooks/bad/' does not resolve to an APIView class",
        "rule 26: demo: IndexView does not declare empty throttle_classes",
        "rule 26: demo: IndexView does not pass request.body to a service",
        "rule 26: demo: IndexView does not declare empty throttle_classes",
        "rule 26: demo: IndexView does not pass request.body to a service",
    ]
    view_guards = _webhook_route_module(
        "path('webhooks/vendor/', views.IndexView.as_view(), name='vendor_webhook')",
        views=no_post_view,
        services=compare_raise,
    )
    assert _violations(checker.rule_26_webhooks, view_guards) == [
        "rule 26: demo: IndexView is not a DRF APIView",
        "rule 26: demo: IndexView does not declare empty permission_classes",
        "rule 26: demo: IndexView does not declare empty throttle_classes",
        "rule 26: demo: IndexView defines no post()",
    ]


def test_webhook_signature_negative_controls() -> None:
    """Dead returns, byte signatures and module calls keep verification."""
    module = _golden_module()
    assert _violations(checker.rule_26_webhooks, module) == []
    dead_return = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    if False:\n"
        "        return body\n"
        "    if not hmac.compare_digest(signature, _expected(body)):\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert _violations(checker.rule_26_webhooks, dead_return) == []
    bytes_signature = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    if not hmac.compare_digest(bytes(signature, 'utf-8'), _expected(body)):\n"
        "        raise ValueError('bad signature')\n"
        "    return body\n"
    )
    assert _violations(checker.rule_26_webhooks, bytes_signature) == []
    module_call = _webhook_route_module(
        "path('webhooks/vendor/', views.IndexView.as_view(), name='vendor_webhook')",
        views=(
            "from rest_framework.views import APIView\n"
            "from quickscale_modules_demo import services\n\n\n"
            "class IndexView(APIView):\n"
            "    authentication_classes = []\n"
            "    permission_classes = []\n"
            "    throttle_classes = []\n\n"
            "    def post(self, request):\n"
            "        return services.handle(\n"
            "            body=request.body,\n"
            "            signature=request.headers['X-Signature'],\n"
            "        )\n"
        ),
        services=(
            "import hmac\n\n\n"
            "def handle(*, body, signature):\n"
            "    if not hmac.compare_digest(signature, _expected(body)):\n"
            "        raise ValueError('bad signature')\n"
            "    return body\n"
        ),
    )
    assert _violations(checker.rule_26_webhooks, module_call) == []


def test_webhook_candidate_loop_controls() -> None:
    """A signature-candidate loop verifies only with a match and a later raise."""
    candidate_loop = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    for candidate in signature.split(' '):\n"
        "        if hmac.compare_digest(candidate, _expected(body)):\n"
        "            return body\n"
        "    raise ValueError('bad signature')\n"
    )
    assert _violations(checker.rule_26_webhooks, candidate_loop) == []
    no_raise = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    for candidate in signature.split(' '):\n"
        "        if hmac.compare_digest(candidate, _expected(body)):\n"
        "            return body\n"
        "    return body\n"
    )
    assert _violations(checker.rule_26_webhooks, no_raise) == [
        "rule 26: demo: IndexView calls handle, which does not verify a signature",
    ]
    loop_else = _webhook_module(
        "import hmac\n\n\n"
        "def handle(*, body, signature):\n"
        "    for candidate in signature.split(' '):\n"
        "        if hmac.compare_digest(candidate, _expected(body)):\n"
        "            return body\n"
        "    else:\n"
        "        return None\n"
        "    raise ValueError('bad signature')\n"
    )
    assert _violations(checker.rule_26_webhooks, loop_else) == [
        "rule 26: demo: IndexView calls handle, which does not verify a signature",
    ]

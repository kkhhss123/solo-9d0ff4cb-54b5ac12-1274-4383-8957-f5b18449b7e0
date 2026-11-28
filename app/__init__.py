"""Flask 演练页：单命名空间 NetworkPolicy 等价清理。"""
from __future__ import annotations

from flask import Flask, jsonify, render_template, request

from .parser import FormError, MAX_POLICIES, parse_form
from .seed import seed_view, view_after_clean, view_from_form
from .solver import solve


def _render(view: dict, result=None, error=None, status: int = 200):
    return (
        render_template(
            "index.html",
            view=view,
            result=result,
            error=error,
            max_policies=MAX_POLICIES,
        ),
        status,
    )


def _result_payload(view: dict, result: dict) -> dict:
    """前端异步应用结果所需的最小 JSON：删除名单、两张矩阵与清理后的录入表。"""
    pod_names = result["pod_names"]
    return {
        "ok": True,
        "removed_names": result["removed_names"],
        "kept_names": result["kept_names"],
        "equivalent": result["equivalent"],
        "pod_names": pod_names,
        "before": [
            [result["before"][(s, d)] for d in pod_names] for s in pod_names
        ],
        "after": [
            [result["after"][(s, d)] for d in pod_names] for s in pod_names
        ],
        "view": view,
    }


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_POLICIES"] = MAX_POLICIES

    @app.get("/")
    def index():
        return render_template(
            "index.html",
            view=seed_view(),
            result=None,
            error=None,
            max_policies=MAX_POLICIES,
        )

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.post("/clean")
    def clean():
        wants_json = "application/json" in (request.headers.get("Accept") or "")

        # 先保留用户的原始录入：校验失败时原样回填，供修改后重试
        view = view_from_form(request.form)
        try:
            pods, policies, deletable = parse_form(request.form)
            result = solve(pods, policies, deletable)
        except FormError as exc:
            message = f"输入有误：{exc}"
            if wants_json:
                return jsonify({"ok": False, "error": message, "view": view}), 400
            return _render(view, error=message, status=400)
        except Exception as exc:  # 求解器意外失败：保留录入并提示原因，便于重试
            app.logger.exception("clean failed")
            message = f"清理失败：{exc}"
            if wants_json:
                return jsonify({"ok": False, "error": message, "view": view}), 500
            return _render(view, error=message, status=500)

        # 清理成功后，策略表只留下剩余策略；下一轮求解以这张表为准，
        # 不会再把本轮已删除的策略当作候选重复清理。Pod 标签保留且仍可继续修改。
        remaining_view = view_after_clean(view, result["removed_indices"])
        if wants_json:
            return jsonify(_result_payload(remaining_view, result))
        return _render(remaining_view, result=result)

    return app

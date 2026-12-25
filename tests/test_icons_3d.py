"""Unit tests for the content-matched animated 3D SVG icon library."""

from __future__ import annotations

from engine.icons_3d import render_3d_icon, resolve_3d_icon_key


def test_resolve_3d_icon_key_matches_content():
    assert resolve_3d_icon_key("রাত ২টায় Ghost Mode শুরু!") == "clock_3d"
    assert resolve_3d_icon_key("ডোপামিন ডিটক্স ও ফোকাস") == "brain_3d"
    assert resolve_3d_icon_key("শৃঙ্খলার অভাব ও লক্ষ্য পূরণে বাধা") == "warning_3d"
    assert resolve_3d_icon_key("ফোন অন্য রুমে রাখুন") == "phone_lock_3d"
    assert resolve_3d_icon_key("প্রতিদিন রাত ১০টায় জবাবদিহি") == "terminal_3d"
    assert resolve_3d_icon_key("৩০ মিনিট ব্যায়াম করুন") == "dumbbell_3d"
    assert resolve_3d_icon_key("আপনার মতামত কমেন্টে জানান") == "chat_3d"
    assert resolve_3d_icon_key("সাবমেরিন ক্যাবল ও ইন্টারনেট") == "cable_3d"
    assert resolve_3d_icon_key("৯০ দিনে জয় নিশ্চিত!") == "trophy_3d"


def test_render_3d_icon_outputs_valid_animated_svg():
    for key in (
        "clock_3d",
        "brain_3d",
        "shield_3d",
        "phone_lock_3d",
        "dumbbell_3d",
        "terminal_3d",
        "rocket_3d",
        "globe_3d",
        "cable_3d",
        "warning_3d",
        "trophy_3d",
        "chat_3d",
    ):
        svg = render_3d_icon(key, size=128)  # type: ignore[arg-type]
        assert svg.startswith("<svg") and svg.endswith("</svg>")
        assert "drop-shadow" in svg
        assert "viewBox=\"0 0 128 128\"" in svg

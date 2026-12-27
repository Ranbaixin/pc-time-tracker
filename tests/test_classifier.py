import pytest

from src.classifier import ActivityClassifier


@pytest.mark.parametrize(("process", "expected"), [
    ("Antigravity.exe", ("开发", "AI开发工具")),
    ("ZCode.exe", ("开发", "AI开发工具")),
    ("cloudmusic.exe", ("娱乐", "音乐")),
    ("Project Console.exe", ("生产力", "项目控制台")),
])
def test_identified_app_has_specific_category(process, expected):
    classifier = ActivityClassifier()
    result = classifier.classify(process, "")
    assert (result["category"], result["sub_category"]) == expected


def test_builtin_rule_still_allows_custom_override():
    classifier = ActivityClassifier()
    classifier.load_custom_rules([{
        "process_match": "Project Console.exe", "category": "自定义", "sub_category": "工具",
    }])
    assert classifier.classify("Project Console.exe", "")["category"] == "自定义"


def test_magpie_rule_distinguishes_gateway_from_other_identically_named_apps(tmp_path):
    classifier = ActivityClassifier()
    executable = tmp_path / "magpie.exe"
    unresolved = classifier.classify(executable.name, "", str(executable))
    assert unresolved["category"] == "其他"

    executable.with_suffix(".com").touch()
    gateway = classifier.classify(executable.name, "", str(executable))
    assert (gateway["category"], gateway["sub_category"]) == ("系统", "AI接口网关")

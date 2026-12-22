from app.chunker import chunk_file, names_in, qualified_path, same_package

CODE = """
package com.shop;

/** A basket. */
public class Cart {
    private int count = 0;

    /** Adds one piece. */
    public void add(Item item) { count += Money.of(item).pieces(); }

    enum Size { S, L; int rank() { return ordinal(); } }
}
"""


def test_one_chunk_per_method_plus_an_overview_per_class():
    chunks = chunk_file("Cart.java", CODE)
    assert [(c.kind, c.class_name, c.name) for c in chunks] == [
        ("class", "Cart", "Cart"), ("method", "Cart", "add"), ("class", "Size", "Size"), ("method", "Size", "rank"),
    ]
    assert chunks[1].text.startswith("/** Adds one piece. */")
    assert chunks[1].line == 8


def test_overview_has_no_method_bodies_and_no_nested_types():
    overview = chunk_file("Cart.java", CODE)[0].text
    assert overview.startswith("/** A basket. */")
    assert "private int count = 0;" in overview
    assert "public void add(Item item);" in overview
    assert "count +=" not in overview
    assert "enum Size" not in overview


def test_non_english_text_is_cut_in_the_right_place():
    chunks = chunk_file("A.java", 'class A { String s = "größe €"; void a() { b(); } void c() { d(); } }')
    assert chunks[0].text == 'class A { String s = "größe €"; void a(); void c(); }'
    assert chunks[2].text == "void c() { d(); }"


def test_broken_code_does_not_crash():
    chunk_file("A.java", "class { void (")
    chunk_file("A.java", "")


def test_names():
    names = names_in(CODE)
    assert names.declared == {"Cart", "Size"}
    assert {"Item", "Money"} <= names.types
    assert "Cart" not in names.types
    assert {"of", "pieces"} <= names.calls


def test_qualified_path():
    assert qualified_path(CODE) == "com/shop/Cart.java"
    assert qualified_path("class Helper {} public final class Foo {}") == "Foo.java"
    assert qualified_path("package ../../etc; class A {}") in ("etc/A.java", "A.java")
    assert qualified_path("// nothing here") is None


def test_tests_get_the_package_of_the_code():
    test = "import java.util.List;\nclass ATest {}"
    assert same_package("package com.example;\n" + test, "class A {}") == "\n" + test  # invented
    assert same_package("package com.example;\n" + test, "package shop;\nclass A {}") == "package shop;\n" + test
    assert same_package(test, "package shop;\nclass A {}") == "package shop;\n" + test  # forgotten
    assert same_package(test, "class A {}") == test

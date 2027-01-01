import unittest
from regexvm import Regex

class TestBasics(unittest.TestCase):
    def test_literal(self):
        self.assertTrue(Regex("abc").match("xxabcyy"))
        self.assertFalse(Regex("abc").match("abx"))

    def test_alt(self):
        r = Regex("cat|dog")
        self.assertTrue(r.match("hotdog"))
        self.assertFalse(r.match("cow"))

    def test_star_plus_opt(self):
        self.assertTrue(Regex("ab*c").match("ac"))
        self.assertTrue(Regex("ab*c").match("abbbc"))
        self.assertTrue(Regex("ab+c").match("abc"))
        self.assertFalse(Regex("ab+c").match("ac"))
        self.assertTrue(Regex("ab?c").match("ac"))

    def test_class(self):
        r = Regex("[a-c]+x")
        self.assertTrue(r.match("bbcx"))
        self.assertFalse(r.match("zzx"))
        self.assertTrue(Regex("[^0-9]+").match("abc"))
        self.assertFalse(Regex("[^0-9]+").match("123"))

    def test_dot(self):
        self.assertTrue(Regex("a.c").match("abc"))
        self.assertFalse(Regex("a.c").match("ac"))

    def test_anchor(self):
        self.assertTrue(Regex("^abc$").match("abc"))
        self.assertFalse(Regex("^abc$").match("xabc"))

    def test_group_span(self):
        hit = Regex("(ab)+c").search("zzababc")
        self.assertIsNotNone(hit)
        s, e, groups = hit
        self.assertEqual("zzababc"[s:e], "ababc")
        self.assertEqual(groups.get(1), "ab")

    def test_findall(self):
        self.assertEqual(Regex("[0-9]+").findall("a1b22c333"), ["1", "22", "333"])

    def test_nested_group(self):
        hit = Regex("((a)b)c").search("abc")
        self.assertEqual(hit[2], {1: "ab", 2: "a"})

    def test_escapes(self):
        self.assertTrue(Regex(r"a\.b").match("a.b"))
        self.assertFalse(Regex(r"a\.b").match("axb"))
        self.assertTrue(Regex(r"a\tb").match("a\tb"))

    def test_syntax_errors(self):
        for bad in ["(", "a)", "[a", "*a", "a\\"]:
            with self.assertRaises(Exception):
                Regex(bad)

if __name__ == "__main__":
    unittest.main(verbosity=1)

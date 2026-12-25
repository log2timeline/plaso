#!/usr/bin/env python3
"""Tests for the regular expression equivalent of a pyparsing grammar."""

import sys
import unittest

import pyparsing

from plaso.lib import grammar_regex


@unittest.skipIf(sys.version_info < (3, 11), "requires atomic groups")
class GrammarRegexTest(unittest.TestCase):
    """Tests for the regular expression equivalent of a pyparsing grammar."""

    # pylint: disable=protected-access

    def setUp(self):
        """Makes preparations before running an individual test."""
        # The text parser plugins change the default whitespace characters.
        whitespace = pyparsing.ParserElement.DEFAULT_WHITE_CHARS
        self.addCleanup(
            pyparsing.ParserElement.set_default_whitespace_chars, whitespace
        )
        pyparsing.ParserElement.set_default_whitespace_chars(" \n\t\r")

        # Elements use the default whitespace characters at the time they are created.
        self._end_of_line = pyparsing.Suppress(pyparsing.LineEnd())
        self._integer = pyparsing.Word(pyparsing.nums).set_parse_action(
            lambda tokens: int(tokens[0], 10)
        )

    def _CheckMatch(self, grammar, string, has_match=True):
        """Checks that the result of a match is the same as that of pyparsing.

        Args:
          grammar (pyparsing.ParserElement): grammar.
          string (str): string.
          has_match (Optional[bool]): True if Match() should have a result, False if
              it should be left to pyparsing.

        Returns:
          GrammarRegex: regular expression equivalent of the grammar.
        """
        grammar = pyparsing.Group(grammar).set_results_name("line")
        grammar.parse_with_tabs()

        regex = grammar_regex.GrammarRegex(grammar)
        expected_match = next(grammar.scan_string(string, max_matches=1), None)

        offset = regex.FindOffset(string)
        if expected_match:
            self.assertIsNotNone(offset)
            self.assertLessEqual(offset, expected_match[1])

        match = None
        if offset is not None:
            match = regex.Match(string, offset=offset)

        self.assertEqual(match is not None, has_match)
        if has_match:
            tokens, start, end = match
            expected_tokens, expected_start, expected_end = expected_match
            self.assertEqual(tokens.as_list(), expected_tokens.as_list())
            self.assertEqual(tokens.as_dict(), expected_tokens.as_dict())
            self.assertEqual(start, expected_start)
            self.assertEqual(end, expected_end)

        return regex

    def testInitialize(self):
        """Tests the __init__ function."""
        regex = grammar_regex.GrammarRegex(pyparsing.Literal("a"))
        self.assertIsNotNone(regex._match_expression)

        # A results name with multiple values is only supported by the search
        # expression.
        grammar = pyparsing.Literal("a").set_results_name("name*")
        regex = grammar_regex.GrammarRegex(grammar)
        self.assertIsNone(regex._match_expression)
        self.assertIsNone(regex.Match("a\n"))
        self.assertEqual(regex.FindOffset("-a\n"), 1)

        with self.assertRaises(grammar_regex.UnsupportedGrammar):
            grammar_regex.GrammarRegex(pyparsing.Forward())

        with self.assertRaises(grammar_regex.UnsupportedGrammar):
            grammar_regex.GrammarRegex(pyparsing.Regex(r"(a|b)\1"))

        with self.assertRaises(grammar_regex.UnsupportedGrammar):
            grammar_regex.GrammarRegex(pyparsing.Literal("a").ignore("#"))

        # An attribute that is not available in the version of pyparsing.
        grammar = pyparsing.CharsNotIn("a")
        del grammar.minLen
        with self.assertRaises(grammar_regex.UnsupportedGrammar):
            grammar_regex.GrammarRegex(grammar)

    def testFindOffset(self):
        """Tests the FindOffset function."""
        regex = grammar_regex.GrammarRegex(self._integer + self._end_of_line)

        self.assertEqual(regex.FindOffset("12\n"), 0)
        # The offset includes the whitespace before the match.
        self.assertEqual(regex.FindOffset("abc 12\n"), 3)
        self.assertEqual(regex.FindOffset("abc\n12\n"), 3)
        self.assertIsNone(regex.FindOffset("abc\n"))

        self.assertEqual(regex.FindOffset("abc 12\n", first_line_only=True), 3)
        self.assertIsNone(regex.FindOffset("abc\nab 12\n", first_line_only=True))

    def testFindOffsetWithRepeats(self):
        """Tests the FindOffset function with repeats."""
        # A repeat of an element that pyparsing can match differently is not
        # supported, since it needs to backtrack.
        element = self._integer.copy().add_condition(lambda tokens: tokens[0] < 100)
        with self.assertRaises(grammar_regex.UnsupportedGrammar):
            grammar_regex.GrammarRegex(pyparsing.OneOrMore(element))

        regex = grammar_regex.GrammarRegex(pyparsing.OneOrMore(self._integer))
        self.assertIsNotNone(regex._match_expression)

    def testMatch(self):
        """Tests the Match function."""
        grammar = (
            pyparsing.Suppress("[")
            + (
                self._integer + pyparsing.Suppress(":") + self._integer
            ).set_results_name("time")
            + pyparsing.Suppress("]")
            + pyparsing.Optional(pyparsing.Word(pyparsing.alphas)).set_results_name(
                "name"
            )
            + (pyparsing.Literal("-") | self._integer).set_results_name("size")
            + pyparsing.Regex(r"(?P<key>\w+)=(?P<value>\w+)?").set_results_name("pair")
            + pyparsing.restOfLine().set_results_name("body")
            + self._end_of_line
        )
        for string in (
            "[12:34] test 56 a=b message\n\n",
            "[12:34] - a= message\n\n",
            "  [12 : 34]\t56 a=b\n\n",
            "junk [12:34] test - a=b message\n\n",
        ):
            self._CheckMatch(grammar, string)

        # A match up to the end of the string is left to pyparsing.
        self._CheckMatch(grammar, "[12:34] - a=b message", has_match=False)

        self._CheckMatch(grammar, "[12:34 - a=b message\n\n", has_match=False)

    def testMatchElements(self):
        """Tests the Match function with elements that have a specific behavior."""
        integer = self._integer
        alphas = pyparsing.Word(pyparsing.alphas)

        for grammar, string in (
            (pyparsing.CharsNotIn(":", max=2) + pyparsing.Literal("c"), "a c\n"),
            (pyparsing.Combine(alphas + "." + integer), "ab.12\n"),
            (pyparsing.Combine(alphas + pyparsing.Optional("." + alphas)), "ab.c\n"),
            (pyparsing.Keyword("ab") | alphas, "abc\n"),
            (pyparsing.LineStart() + alphas, "ab\n"),
            (pyparsing.OneOrMore(integer), "1 2 3\n"),
            (pyparsing.QuotedString('"', esc_char="\\"), '"a \\" b"\n'),
            (pyparsing.SkipTo(":") + ":", "a b: c\n"),
            (pyparsing.SkipTo(":", fail_on="-"), "a b-: c\n"),
            (alphas + pyparsing.White(" ") + alphas, "a  b\n"),
            (pyparsing.Word("ab ", max=2), "ab c\n"),
            (pyparsing.ZeroOrMore(alphas + ",") + alphas, "a, b, c\n"),
            (~integer + pyparsing.Word(pyparsing.alphanums), "12 a1\n"),
        ):
            self._CheckMatch(grammar, string)

    def testMatchLongest(self):
        """Tests the Match function with alternatives with a longest match."""
        integer = self._integer
        short = integer.set_results_name("a") + integer.set_results_name("b")
        long = integer.set_results_name("c") + short

        for grammar in (long ^ short, short ^ long):
            self._CheckMatch(grammar + ":", "1 2 3:\n")
            self._CheckMatch(grammar + ":", "1 2:\n")

        # The first alternative is used if both have the same size.
        first = pyparsing.Word(pyparsing.nums).set_results_name("a")
        second = pyparsing.Word(pyparsing.alphanums).set_results_name("b")
        self._CheckMatch(first ^ second, "12\n")
        self._CheckMatch(second ^ first, "12\n")

        # The match is left to pyparsing if the expected alternative is not
        # the longest.
        self._CheckMatch(first ^ second, "12a\n", has_match=False)

        # Without a match the next alternative should not be used if another choice
        # in the first alternative could have resulted in a match.
        grammar = pyparsing.Group((first ^ second) + "-") | pyparsing.Group(first)
        self._CheckMatch(grammar, "12a-\n", has_match=False)

    def testMatchWithNotAny(self):
        """Tests the Match function with an element that should not match."""
        end_of_line = pyparsing.LineEnd()
        word = pyparsing.Word(pyparsing.alphanums)

        self._CheckMatch(~self._integer + word + end_of_line, "a1\n\n")

        # Pyparsing calls the parse actions of the element that should not match, hence
        # it matches 101 because the condition rejects it.
        small = self._integer.copy().add_condition(lambda tokens: tokens[0] < 100)
        grammar = ~small + word + end_of_line
        self.assertEqual(grammar.parse_string("101\n").as_list(), ["101", "\n"])

        with self.assertRaises(grammar_regex.UnsupportedGrammar):
            grammar_regex.GrammarRegex(grammar)

    def testMatchWithParseActionThatFails(self):
        """Tests the Match function with a parse action that raises."""
        for exception_class in (AttributeError, IndexError, TypeError):
            # pylint: disable=cell-var-from-loop
            def RaiseException(unused_tokens):
                raise exception_class("test")

            grammar = pyparsing.Word("a").add_parse_action(RaiseException)
            regex = grammar_regex.GrammarRegex(grammar)
            self.assertIsNone(regex.Match("a\n"))

    def testMatchWithParsedElement(self):
        """Tests the Match function with an element parsed by pyparsing."""
        element = (self._integer + self._integer).add_condition(
            lambda tokens: tokens[0] < tokens[1]
        )
        grammar = pyparsing.Word(pyparsing.alphas) + element.set_results_name("range")

        self._CheckMatch(grammar, "ab 1 2 c\n")
        self._CheckMatch(grammar, "ab 2 1 c\n", has_match=False)
        self._CheckMatch(grammar, "ab 1\t2 c\n")

        # The element looks ahead past the end of the line.
        word = pyparsing.Word(pyparsing.alphas)
        last_word = word.copy().add_parse_action(lambda tokens: tokens[0].upper())
        element = (~(word + word) + last_word) | word
        element.add_condition(lambda tokens: len(tokens) == 1)
        grammar = pyparsing.Literal("1") + element

        self._CheckMatch(grammar, "1 a\n2 b\n")
        self._CheckMatch(grammar, "1 a\nb\n")

        # The element keeps its own whitespace characters when the default changes, as
        # is done by the text parser plugins after the grammar is defined.
        element = ~(word + word) + last_word
        grammar = pyparsing.Literal("1") + (element | self._integer)
        range_element = (self._integer + self._integer).add_condition(
            lambda tokens: tokens[0] < tokens[1]
        )
        range_grammar = pyparsing.Word(pyparsing.alphas) + range_element
        pyparsing.ParserElement.set_default_whitespace_chars(" ")

        self._CheckMatch(range_grammar, "ab 1\t2 c\n")
        self._CheckMatch(grammar, "1 a\nb\n", has_match=False)
        pyparsing.ParserElement.set_default_whitespace_chars(" \n\t\r")

        # The text before the element is not available to pyparsing.
        grammar = pyparsing.Word("a") + pyparsing.OneOrMore(pyparsing.Regex(r"\bb"))
        regex = grammar_regex.GrammarRegex(grammar)
        self.assertIsNone(regex._match_expression)

    def testMatchWithLongestMatchOfTriedAlternative(self):
        """Tests the Match function with a longest match with a parse action."""
        # Pyparsing uses "ab" for the first element, after which the word does not
        # match, hence the longest match is that of the text.
        word = pyparsing.Word("ab")
        condition_word = word.copy().add_condition(lambda tokens: True)
        first_element = (
            pyparsing.Regex("(?:a)?b") | pyparsing.Regex("a*|b") | condition_word
        )
        text = pyparsing.CharsNotIn("-\n")
        grammar = word ^ ((first_element + word) | text)

        self._CheckMatch(grammar, 'ab"-\n', has_match=False)

    def testMatchWithParseActionThatRejects(self):
        """Tests the Match function with a parse action that rejects the tokens."""
        small_integer = self._integer.copy().add_condition(
            lambda tokens: tokens[0] < 100
        )
        number = small_integer.set_results_name("small") | self._integer

        self._CheckMatch(number, "99\n")
        self._CheckMatch(number, "101\n", has_match=False)

        grammar = (
            pyparsing.Group((small_integer | pyparsing.Word("0123456789a")) + "-")
            | self._integer
        )
        self._CheckMatch(grammar, "99-\n")
        self._CheckMatch(grammar, "101a-\n", has_match=False)


if __name__ == "__main__":
    unittest.main()

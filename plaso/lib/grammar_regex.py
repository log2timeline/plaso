"""Regular expression equivalent of a pyparsing grammar."""

import re

import pyparsing


class UnsupportedGrammar(Exception):
    """Raised when a grammar has no regular expression equivalent."""


class GrammarRegex:
    """Regular expression equivalent of a pyparsing grammar.

    Pyparsing calls multiple Python functions for every element of a grammar.
    This class translates a grammar into regular expressions, so that a string is
    matched with a single call:

    * the match expression makes the same choices as pyparsing, which does not
      reconsider an element once it matched. This is the behavior of an atomic
      group or possessive quantifier, which require Python 3.11 or later. The
      tokens are created from the groups and passed to the parse actions of
      the grammar.
    * the search expression matches every string the grammar can match, and
      possibly more, since it does not know if a parse action, such as
      a condition, will reject the tokens.

    If the match expression has no result pyparsing should be used, unless
    the search expression has no result either. Note that this can call a parse
    action more than once for the same tokens.
    """

    # Elements where pyparsing continues if an element they contain does not match.
    _CHOICE_TYPES = (
        pyparsing.MatchFirst,
        pyparsing.OneOrMore,
        pyparsing.Opt,
        pyparsing.Or,
        pyparsing.ZeroOrMore,
    )

    # Names and constants used by parse actions that only convert a token.
    _CONVERSION_CONSTANTS = frozenset([None, 0, 10])
    _CONVERSION_NAMES = frozenset(["int", "strip"])

    _DEFAULT_VALUE_NOT_SET = pyparsing.Opt("-").defaultValue

    _FLAGS = {
        re.ASCII: "a",
        re.DOTALL: "s",
        re.IGNORECASE: "i",
        re.MULTILINE: "m",
    }

    # Elements of a regular expression pattern needed to rewrite its groups.
    _PATTERN_ELEMENTS = re.compile(
        r"(?P<unsupported>\\[1-9]|\(\?(?:P=|\(|[aiLmsux]+\)))|\\.|"
        r"\[\^?\]?(?:\\.|[^\]\\])*\]|\(\?P<(?P<name>\w+)>|(?P<group>\((?!\?))|.",
        re.DOTALL,
    )

    _LOOK_BEHIND = re.compile(r"\\[AbB]|\(\?<[=!]|(?<![\[\\])\^")

    # Patterns of elements that have no tokens.
    _PATTERNS = {
        pyparsing.Empty: "",
        pyparsing.LineStart: "(?m:^)",
        pyparsing.StringEnd: r"\Z",
    }

    # Elements that have the matched text as their token.
    _TEXT_TYPES = frozenset(
        [
            pyparsing.CharsNotIn,
            pyparsing.Combine,
            pyparsing.Keyword,
            pyparsing.LineEnd,
            pyparsing.Literal,
            pyparsing.Regex,
            pyparsing.SkipTo,
            pyparsing.White,
            pyparsing.Word,
            # Pyparsing uses a different type for literals of a single character.
            type(pyparsing.Literal("-")),
        ]
    )

    _TRANSLATE_METHODS = {
        pyparsing.And: "_TranslateAnd",
        pyparsing.CharsNotIn: "_TranslateCharsNotIn",
        pyparsing.Combine: "_TranslateCombine",
        pyparsing.Group: "_TranslateGroup",
        pyparsing.Keyword: "_TranslateKeyword",
        pyparsing.LineEnd: "_TranslateLineEnd",
        pyparsing.Literal: "_TranslateLiteral",
        type(pyparsing.Literal("-")): "_TranslateLiteral",
        pyparsing.MatchFirst: "_TranslateMatchFirst",
        pyparsing.NotAny: "_TranslateNotAny",
        pyparsing.OneOrMore: "_TranslateMultipleMatch",
        pyparsing.Opt: "_TranslateOpt",
        pyparsing.Or: "_TranslateOr",
        pyparsing.QuotedString: "_TranslateQuotedString",
        pyparsing.Regex: "_TranslateRegex",
        pyparsing.SkipTo: "_TranslateSkipTo",
        pyparsing.Suppress: "_TranslateSuppress",
        pyparsing.White: "_TranslateWhite",
        pyparsing.Word: "_TranslateWord",
        pyparsing.ZeroOrMore: "_TranslateMultipleMatch",
    }

    def __init__(self, grammar):
        """Initializes a regular expression equivalent of a pyparsing grammar.

        Args:
          grammar (pyparsing.ParserElement): grammar.

        Raises:
          UnsupportedGrammar: if the grammar has no regular expression equivalent.
        """
        super().__init__()
        self._get_tokens = None
        self._is_exact = False
        self._is_predicate = False
        self._match_expression = None
        # The first group of the match expression marks the start of the match.
        self._number_of_groups = 1

        grammar.streamline()

        pattern = self._TranslateSearch(grammar)
        self._line_search_expression = self._CompilePattern(f"[^\\n]*?(){pattern:s}")
        self._search_expression = self._CompilePattern(pattern)

        self._is_exact = True
        try:
            pattern, self._get_tokens = self._TranslateElement(grammar, True)
        except UnsupportedGrammar:
            return

        whitespace = self._GetWhitespacePattern(grammar.whiteChars)
        self._match_expression = self._CompilePattern(f"{whitespace:s}(){pattern:s}")

    def _AddGroup(self, pattern):
        """Adds a group.

        Args:
          pattern (str): regular expression pattern.

        Returns:
          tuple[str, int]: pattern of the group and the number of the group.
        """
        self._number_of_groups += 1
        return f"({pattern:s})", self._number_of_groups

    def _CompilePattern(self, pattern):
        """Compiles a regular expression pattern.

        Args:
          pattern (str): regular expression pattern.

        Returns:
          re.Pattern: regular expression.

        Raises:
          UnsupportedGrammar: if the pattern is not supported, such as atomic groups
              by Python 3.10.
        """
        try:
            return re.compile(pattern)
        except (OverflowError, RecursionError, re.error) as exception:
            raise UnsupportedGrammar(
                f"Unable to compile pattern with error: {exception!s}"
            )

    def _CreateParseResults(self, match, get_tokens):
        """Creates parse results.

        Args:
          match (re.Match): match of the match expression.
          get_tokens (function): function to create the tokens or None if there are
              no tokens.

        Returns:
          pyparsing.ParseResults: parsed tokens.
        """
        tokens = []
        names = []
        if get_tokens:
            get_tokens(match, tokens, names)

        results = pyparsing.ParseResults(tokens)
        for name, value in names:
            results[name] = value

        return results

    def _GetCharacterSetPattern(self, characters, negate=False):
        """Retrieves the pattern of a set of characters.

        Args:
          characters (set[str]): characters.
          negate (Optional[bool]): True if the pattern should match characters that
              are not in the set.

        Returns:
          str: regular expression pattern.
        """
        character_set = "".join(map(re.escape, sorted(characters)))
        prefix = "^" if negate else ""
        return f"[{prefix:s}{character_set:s}]"

    def _GetRepeatPattern(self, minimum, maximum):
        """Retrieves the pattern of a repeat that matches as much as possible.

        Args:
          minimum (int): minimum number of repeats.
          maximum (int): maximum number of repeats, where a value larger than
              the maximum string size represents no maximum.

        Returns:
          str: regular expression pattern.
        """
        upper_bound = f"{maximum:d}" if maximum < 65536 else ""
        return f"{{{minimum:d},{upper_bound:s}}}+"

    def _GetSkippedWhitespace(self, element, skip_whitespace=True):
        """Retrieves the whitespace that is always skipped before an element.

        Args:
          element (pyparsing.ParserElement): element.
          skip_whitespace (Optional[bool]): True if the element itself should skip
              whitespace.

        Returns:
          set[str]: whitespace characters.
        """
        characters = set()
        if skip_whitespace and element.skipWhitespace:
            characters.update(element.whiteChars)

        nested_characters = set()
        if isinstance(element, pyparsing.And):
            nested_characters = self._GetSkippedWhitespace(
                element.exprs[0], skip_whitespace=False
            )
        elif isinstance(element, (pyparsing.MatchFirst, pyparsing.Or)):
            nested_characters = set.intersection(
                *map(self._GetSkippedWhitespace, element.exprs)
            )
        elif isinstance(
            element, (pyparsing.Combine, pyparsing.Group, pyparsing.Suppress)
        ):
            nested_characters = self._GetSkippedWhitespace(
                element.expr, skip_whitespace=False
            )

        # Whitespace is skipped by the element first, hence a mixture of whitespace is
        # only skipped as a whole if one set contains the other.
        return nested_characters if nested_characters >= characters else characters

    def _GetWhitespacePattern(self, characters):
        """Retrieves the pattern of the whitespace pyparsing skips.

        Args:
          characters (set[str]): whitespace characters.

        Returns:
          str: regular expression pattern.
        """
        if not characters:
            return ""

        return f"{self._GetCharacterSetPattern(characters):s}*+"

    def _GetGuardPattern(self, element):
        """Retrieves the pattern to only continue if pyparsing would as well.

        The match expression can fail to match an element that pyparsing does match,
        if pyparsing makes another choice, for example because a parse action rejects
        the first alternative.

        Args:
          element (pyparsing.ParserElement): element that did not match.

        Returns:
          str: regular expression pattern, which is empty if not needed.

        Raises:
          UnsupportedGrammar: if the element is not supported.
        """
        # Note that pyparsing does not call parse actions if it only tries an element.
        if (
            not self._is_exact
            or self._is_predicate
            or not any(
                isinstance(sub_element, self._CHOICE_TYPES)
                and self._HasChoice(sub_element)
                for sub_element in element.visit_all()
            )
        ):
            return ""

        pattern = self._TranslatePredicate(element, is_exact=False)
        return f"(?!{pattern:s})"

    def _GetMinimumSize(self, element):
        """Retrieves an estimate of the minimum size of a match.

        Args:
          element (pyparsing.ParserElement): element.

        Returns:
          int: estimated minimum size.
        """
        if isinstance(element, pyparsing.And):
            return sum(map(self._GetMinimumSize, element.exprs))

        if isinstance(element, (pyparsing.MatchFirst, pyparsing.Or)):
            return min(map(self._GetMinimumSize, element.exprs))

        if isinstance(element, pyparsing.Literal):
            return len(element.match)

        if isinstance(element, pyparsing.Word):
            return element.minLen

        if isinstance(
            element, (pyparsing.Combine, pyparsing.Group, pyparsing.Suppress)
        ):
            return self._GetMinimumSize(element.expr)

        return 0

    def _HasChoice(self, element):
        """Determines if a match of an element can be different in pyparsing.

        Args:
          element (pyparsing.ParserElement): element.

        Returns:
          bool: True if the element contains parse actions that can reject a match
              or alternatives of which the longest match is used.
        """
        return any(
            isinstance(sub_element, pyparsing.Or)
            or not all(
                self._IsConversion(sub_element, parse_action)
                for parse_action in sub_element.parseAction
            )
            for sub_element in element.visit_all()
        )

    def _HasLongestMatch(self, element):
        """Determines if an element contains alternatives with a longest match.

        Args:
          element (pyparsing.ParserElement): element.

        Returns:
          bool: True if the element contains alternatives of which the longest match
              is used.
        """
        return any(
            isinstance(sub_element, pyparsing.Or) for sub_element in element.visit_all()
        )

    def _HasLookBehind(self, element):
        """Determines if a match of an element can depend on the text before it.

        Args:
          element (pyparsing.ParserElement): element.

        Returns:
          bool: True if the element contains the start of a line, a keyword or
              a regular expression with a boundary or look-behind assertion.
        """
        return any(
            isinstance(sub_element, (pyparsing.Keyword, pyparsing.LineStart))
            or (
                isinstance(sub_element, pyparsing.Regex)
                and self._LOOK_BEHIND.search(sub_element.re.pattern)
            )
            or (isinstance(sub_element, pyparsing.Word) and sub_element.asKeyword)
            for sub_element in element.visit_all()
        )

    def _IsConversion(self, element, parse_action):
        """Determines if a parse action only converts the text of an element.

        Args:
          element (pyparsing.ParserElement): element.
          parse_action (function): parse action.

        Returns:
          bool: True if the parse action is known to only convert the first token,
              such as "lambda tokens: int(tokens[0], 10)", and therefore cannot
              reject a match. False if the parse action rejects or is not known.
        """
        if not isinstance(element, (pyparsing.Regex, pyparsing.SkipTo, pyparsing.Word)):
            return False

        code = getattr(parse_action, "__code__", None)
        if code and "func" in code.co_freevars:
            # Pyparsing wraps a parse action in a function.
            index = code.co_freevars.index("func")
            parse_action = parse_action.__closure__[index].cell_contents
            code = getattr(parse_action, "__code__", None)

        return (
            code is not None
            and not code.co_freevars
            and self._CONVERSION_NAMES.issuperset(code.co_names)
            and self._CONVERSION_CONSTANTS.issuperset(code.co_consts)
        )

    def _IsText(self, element):
        """Determines if the tokens of an element combined are the matched text.

        Args:
          element (pyparsing.ParserElement): element.

        Returns:
          bool: True if the tokens combined are the same as the matched text.
        """
        return not any(
            sub_element.parseAction
            or sub_element.resultsName
            or (sub_element.skipWhitespace and sub_element.whiteChars)
            or isinstance(
                sub_element,
                (
                    pyparsing.Group,
                    pyparsing.Or,
                    pyparsing.QuotedString,
                    pyparsing.Suppress,
                ),
            )
            or (isinstance(sub_element, pyparsing.Regex) and sub_element.re.groupindex)
            for sub_element in element.visit_all()
        )

    def _JoinAlternatives(self, element, patterns):
        """Joins the patterns of alternatives.

        Args:
          element (pyparsing.ParserElement): element.
          patterns (list[str]): regular expression patterns of the alternatives.

        Returns:
          str: regular expression pattern.
        """
        # Allow the search expression to try the next alternative, since pyparsing
        # does not necessarily use the first match.
        prefix = "?>" if self._is_exact or not self._HasChoice(element) else "?:"
        pattern = "|".join(patterns)
        return f"({prefix:s}{pattern:s})"

    def _TranslateElement(self, element, create_tokens, skip_whitespace=True):
        """Translates an element into a regular expression pattern.

        Args:
          element (pyparsing.ParserElement): element.
          create_tokens (bool): True if a function to create the tokens is needed.
          skip_whitespace (Optional[bool]): True if whitespace preceding the element
              should be skipped.

        Returns:
          tuple[str, function]: regular expression pattern and function that adds
              the tokens and named results of a match to a list, or None if
              the element has no tokens.

        Raises:
          UnsupportedGrammar: if the element is not supported.
        """
        element_type = type(element)
        if (
            (
                element_type not in self._PATTERNS
                and element_type not in self._TRANSLATE_METHODS
            )
            or element.callDuringTry
            or element.debug
            or element.failAction
            or element.ignoreExprs
            # The start of a line has its own method to skip whitespace.
            or (skip_whitespace and isinstance(element, pyparsing.LineStart))
            or (create_tokens and not element.modalResults)
        ):
            raise UnsupportedGrammar(f"Unsupported element: {element!s}")

        if (
            create_tokens
            and element.parseAction
            and element_type not in self._TEXT_TYPES
        ):
            pattern, get_tokens = self._TranslateParsedElement(element)
        elif element_type in self._PATTERNS:
            pattern, get_tokens = self._PATTERNS[element_type], None
        else:
            method = getattr(self, self._TRANSLATE_METHODS[element_type])
            try:
                pattern, get_tokens = method(element, create_tokens)
            except AttributeError as exception:
                # The attributes of an element depend on the version of pyparsing.
                raise UnsupportedGrammar(
                    f"Unsupported element: {element!s} with error: {exception!s}"
                )

        if skip_whitespace and element.callPreparse and element.skipWhitespace:
            whitespace = self._GetWhitespacePattern(element.whiteChars)
            pattern = f"{whitespace:s}{pattern:s}"

        return pattern, get_tokens

    def _TranslateParsedElement(self, element):
        """Translates an element of which the tokens are created by pyparsing.

        Args:
          element (pyparsing.ParserElement): element.

        Returns:
          tuple[str, function]: regular expression pattern and function.
        """
        # Within alternatives with a longest match the tokens can be different if
        # a parse action rejects one of the alternatives.
        if (
            self._HasLongestMatch(element)
            or self._HasLookBehind(element)
            or not all(sub_element.modalResults for sub_element in element.visit_all())
        ):
            raise UnsupportedGrammar(f"Unsupported element: {element!s}")

        pattern, _ = self._TranslateElement(element, False, skip_whitespace=False)
        pattern, group = self._AddGroup(pattern)

        # Add a token with the end offset, to check that pyparsing matches the same
        # text.
        end_offset = pyparsing.Empty().leave_whitespace()
        end_offset.add_parse_action(lambda unused_string, offset, unused_tokens: offset)
        # Do not copy the element, since a copy uses the current default whitespace
        # characters instead of those of the element.
        grammar = pyparsing.And([element, end_offset]).parse_with_tabs()
        # The whitespace before the element is already skipped, if needed.
        grammar.leave_whitespace(recursive=False)

        def GetTokens(match, tokens, names):
            start, end = match.span(group)

            # Include the text after the match since the element can look ahead.
            results = grammar.parse_string(match.string[start:])
            if results.pop() != end - start:
                raise pyparsing.ParseException(match.string, end)

            tokens.extend(results)
            names.extend(results.items())

        return pattern, GetTokens

    def _TranslateText(self, element, pattern, create_tokens):
        """Translates an element that has the matched text as its token.

        Args:
          element (pyparsing.ParserElement): element.
          pattern (str): regular expression pattern of the element.
          create_tokens (bool): True if a function to create the tokens is needed.

        Returns:
          tuple[str, function]: regular expression pattern and function.
        """
        if not create_tokens:
            return pattern, None

        pattern, group = self._AddGroup(pattern)
        name = element.resultsName
        parse_actions = element.parseAction

        def GetTextToken(match, tokens, names):
            text = match[group]
            tokens.append(text)
            if name:
                names.append((name, text))

        def GetParseActionTokens(match, tokens, names):
            results = pyparsing.ParseResults(match[group], name, aslist=False)
            for parse_action in parse_actions:
                value = parse_action(match.string, match.start(group), results)
                if value is not None and value is not results:
                    results = pyparsing.ParseResults(value, name, aslist=False)

            tokens.extend(results)
            names.extend(results.items())

        return pattern, GetParseActionTokens if parse_actions else GetTextToken

    def _TranslateWrapper(self, element, get_tokens):
        """Adds the results name of an element to a function to create tokens.

        Args:
          element (pyparsing.ParserElement): element.
          get_tokens (function): function to create the tokens of the element.

        Returns:
          function: function to create the tokens.
        """
        name = element.resultsName
        if not name or not get_tokens:
            return get_tokens

        as_list = element.saveAsList

        def GetNamedTokens(match, tokens, names):
            number_of_tokens = len(tokens)
            get_tokens(match, tokens, names)

            values = tokens[number_of_tokens:]
            if as_list:
                names.append((name, pyparsing.ParseResults(values)))
            elif values:
                names.append((name, values[0]))

        return GetNamedTokens

    def _TranslateAlternatives(
        self, element, create_tokens, alternatives, use_longest=False
    ):
        """Translates alternatives.

        Args:
          element (pyparsing.ParserElement): element.
          create_tokens (bool): True if a function to create the tokens is needed.
          alternatives (iterable[tuple[int, pyparsing.ParserElement]]): index and
              element of the alternatives, in the order they should be tried.
          use_longest (Optional[bool]): True if the function to create the tokens
              should check that the alternative that matched is the longest.

        Returns:
          tuple[str, function]: regular expression pattern and function.
        """
        alternatives = list(alternatives)

        guard = ""
        patterns = []
        functions = []
        for number, (index, sub_element) in enumerate(alternatives):
            prefix = guard
            next_guard = self._GetGuardPattern(sub_element)
            groups = []
            if use_longest:
                for other_index, other_element in alternatives[number + 1 :]:
                    if self._HasLongestMatch(other_element):
                        # The size cannot be determined, hence do not allow both.
                        pattern = self._TranslatePredicate(
                            other_element, is_exact=False
                        )
                        prefix = f"{prefix:s}(?!{pattern:s})"
                        pattern = self._TranslatePredicate(sub_element, is_exact=False)
                        next_guard = f"(?!{pattern:s})"
                        continue

                    pattern = self._TranslatePredicate(other_element)
                    pattern, group = self._AddGroup(pattern)
                    prefix = f"{prefix:s}(?:(?={pattern:s}))?+"
                    groups.append((group, other_index < index))

            pattern, get_tokens = self._TranslateElement(sub_element, create_tokens)
            pattern = f"{prefix:s}{pattern:s}"
            if create_tokens:
                # Mark the alternative that matched with an empty group.
                marker, marker_group = self._AddGroup("")
                pattern = f"{pattern:s}{marker:s}"
                functions.append((marker_group, groups, get_tokens))

            patterns.append(pattern)
            guard = f"{guard:s}{next_guard:s}"

        def GetTokens(match, tokens, names):
            for marker_group, groups, function in functions:
                end = match.start(marker_group)
                if end != -1:
                    for group, is_preferred in groups:
                        other_end = match.end(group)
                        if other_end > end or (is_preferred and other_end == end):
                            raise pyparsing.ParseException(match.string, end)

                    if function:
                        function(match, tokens, names)
                    break

        get_tokens = self._TranslateWrapper(element, GetTokens)
        pattern = self._JoinAlternatives(element, patterns)
        return pattern, get_tokens if create_tokens else None

    # The arguments and return value of the following methods are the same as those
    # of _TranslateElement.

    def _TranslateAnd(self, element, create_tokens):
        """Translates a sequence of elements."""
        patterns = []
        functions = []
        for index, sub_element in enumerate(element.exprs):
            pattern, get_tokens = self._TranslateElement(
                sub_element, create_tokens, skip_whitespace=index > 0
            )
            patterns.append(pattern)
            if get_tokens:
                functions.append(get_tokens)

        def GetTokens(match, tokens, names):
            for function in functions:
                function(match, tokens, names)

        get_tokens = self._TranslateWrapper(element, GetTokens)
        return "".join(patterns), get_tokens if create_tokens else None

    def _TranslateCharsNotIn(self, element, create_tokens):
        """Translates one or more characters that are not in a set."""
        character_set = self._GetCharacterSetPattern(element.notChars, negate=True)
        repeat = self._GetRepeatPattern(element.minLen, element.maxLen)
        return self._TranslateText(
            element, f"{character_set:s}{repeat:s}", create_tokens
        )

    def _TranslateCombine(self, element, create_tokens):
        """Translates elements of which the tokens are combined."""
        if create_tokens and (element.joinString or not self._IsText(element.expr)):
            return self._TranslateParsedElement(element)

        pattern, _ = self._TranslateElement(element.expr, False, skip_whitespace=False)
        return self._TranslateText(element, pattern, create_tokens)

    def _TranslateGroup(self, element, create_tokens):
        """Translates an element of which the tokens are grouped."""
        # A group that creates a Python list instead of parse results.
        if isinstance(element.postParse("", 0, []), pyparsing.ParseResults.List):
            raise UnsupportedGrammar(f"Unsupported element: {element!s}")

        pattern, get_tokens = self._TranslateElement(
            element.expr, create_tokens, skip_whitespace=False
        )
        name = element.resultsName

        def GetGroupTokens(match, tokens, names):
            results = self._CreateParseResults(match, get_tokens)
            tokens.append(results)
            if name:
                names.append((name, results))

        return pattern, GetGroupTokens if create_tokens else None

    def _TranslateKeyword(self, element, create_tokens):
        """Translates a literal that is not part of a longer word."""
        if element.caseless:
            raise UnsupportedGrammar(f"Unsupported element: {element!s}")

        character_set = self._GetCharacterSetPattern(element.ident_chars)
        literal = re.escape(element.match)
        return self._TranslateText(
            element,
            f"(?<!{character_set:s}){literal:s}(?!{character_set:s})",
            create_tokens,
        )

    def _TranslateLineEnd(self, element, create_tokens):
        """Translates the end of a line."""
        # Note that at the end of the string pyparsing creates no token, but
        # that Match() does not support a match up to the end of the string.
        return self._TranslateText(element, r"(?:\n|\Z)", create_tokens)

    def _TranslateLiteral(self, element, create_tokens):
        """Translates a literal."""
        return self._TranslateText(element, re.escape(element.match), create_tokens)

    def _TranslateMatchFirst(self, element, create_tokens):
        """Translates alternatives of which the first match is used."""
        return self._TranslateAlternatives(
            element, create_tokens, enumerate(element.exprs)
        )

    def _TranslateMultipleMatch(self, element, create_tokens):
        """Translates an element that is repeated."""
        if create_tokens:
            return self._TranslateParsedElement(element)

        # A repeat should never backtrack, since that allows for lines that take
        # quadratic or exponential time to search, hence a repeat of an element that
        # pyparsing can match differently is not supported.
        if element.not_ender or self._HasChoice(element):
            raise UnsupportedGrammar(f"Unsupported element: {element!s}")

        pattern, _ = self._TranslateElement(element.expr, False)
        minimum = 0 if isinstance(element, pyparsing.ZeroOrMore) else 1
        # Pyparsing versions before 3.3.3 have no maximum.
        maximum = getattr(element, "max_count", None) or ""
        return f"(?:{pattern:s}){{{minimum:d},{maximum!s}}}+", None

    def _TranslateNotAny(self, element, unused_create_tokens):
        """Translates an element that should not match."""
        # Contrary to other predicates, pyparsing calls the parse actions here.
        if self._HasChoice(element.expr):
            raise UnsupportedGrammar(f"Unsupported element: {element!s}")

        pattern = self._TranslatePredicate(element.expr)
        return f"(?!{pattern:s})", None

    def _TranslateOpt(self, element, create_tokens):
        """Translates an optional element."""
        if element.defaultValue is not self._DEFAULT_VALUE_NOT_SET:
            raise UnsupportedGrammar(f"Unsupported element: {element!s}")

        pattern, get_tokens = self._TranslateElement(
            element.expr, create_tokens, skip_whitespace=False
        )
        get_tokens = self._TranslateWrapper(element, get_tokens)

        group = None
        if get_tokens:
            marker, group = self._AddGroup("")
            pattern = f"{pattern:s}{marker:s}"

        def GetOptionalTokens(match, tokens, names):
            if match.start(group) != -1:
                get_tokens(match, tokens, names)

        guard = self._GetGuardPattern(element.expr)
        pattern = self._JoinAlternatives(element, [pattern, guard])
        return pattern, GetOptionalTokens if get_tokens else None

    def _TranslateOr(self, element, create_tokens):
        """Translates alternatives of which the longest match is used."""
        # Start with the alternative that is most likely the longest.
        alternatives = sorted(
            enumerate(element.exprs),
            key=lambda alternative: self._GetMinimumSize(alternative[1]),
            reverse=True,
        )
        return self._TranslateAlternatives(
            element, create_tokens, alternatives, use_longest=create_tokens
        )

    def _TranslatePredicate(self, element, is_exact=True, skip_whitespace=True):
        """Translates an element that is only tried.

        Args:
          element (pyparsing.ParserElement): element.
          is_exact (Optional[bool]): True if the pattern should not match if pyparsing
              does not. This requires that pyparsing does not call the parse actions
              when it tries the element, which it does for NotAny, or that the parse
              actions cannot reject a match.
          skip_whitespace (Optional[bool]): True if whitespace preceding the element
              should be skipped.

        Returns:
          str: regular expression pattern.

        Raises:
          UnsupportedGrammar: if the element is not supported.
        """
        if is_exact and self._HasLongestMatch(element):
            raise UnsupportedGrammar(f"Unsupported element: {element!s}")

        previous_state = (self._is_exact, self._is_predicate)
        self._is_exact = is_exact
        self._is_predicate = True
        try:
            pattern, _ = self._TranslateElement(
                element, False, skip_whitespace=skip_whitespace
            )
        finally:
            self._is_exact, self._is_predicate = previous_state

        return pattern

    def _TranslateQuotedString(self, element, create_tokens):
        """Translates a quoted string."""
        if create_tokens:
            return self._TranslateParsedElement(element)

        return self._TranslateRegularExpression(element.re, False)[0], None

    def _TranslateRegex(self, element, create_tokens):
        """Translates a regular expression."""
        if element.asGroupList or element.asMatch:
            raise UnsupportedGrammar(f"Unsupported element: {element!s}")

        if not create_tokens:
            return self._TranslateRegularExpression(element.re, False)[0], None

        if not element.re.groupindex:
            pattern, _ = self._TranslateRegularExpression(element.re, False)
            return self._TranslateText(element, pattern, True)

        if element.parseAction:
            return self._TranslateParsedElement(element)

        # Reserve the group of the text, since it precedes the named groups.
        _, text_group = self._AddGroup("")
        pattern, groups = self._TranslateRegularExpression(element.re, True)
        name = element.resultsName

        def GetTokens(match, tokens, names):
            text = match[text_group]
            tokens.append(text)
            for key, group in groups:
                names.append((key, match[group]))

            if name:
                names.append((name, text))

        return f"({pattern:s})", GetTokens

    def _TranslateRegularExpression(self, expression, add_groups):
        """Translates a regular expression so that it can be part of a pattern.

        Args:
          expression (re.Pattern): regular expression.
          add_groups (bool): True if the named groups should be preserved.

        Returns:
          tuple[str, list[tuple[str, int]]]: regular expression pattern and names
              and numbers of the groups.

        Raises:
          UnsupportedGrammar: if the regular expression is not supported.
        """
        if expression.flags & (re.LOCALE | re.VERBOSE):
            raise UnsupportedGrammar(f"Unsupported pattern: {expression.pattern:s}")

        groups = []
        segments = []
        for match in self._PATTERN_ELEMENTS.finditer(expression.pattern):
            if match["unsupported"]:
                raise UnsupportedGrammar(f"Unsupported pattern: {expression.pattern:s}")

            if match["name"] and add_groups:
                _, group = self._AddGroup("")
                groups.append((match["name"], group))
                segments.append("(")
            elif match["name"] or match["group"]:
                segments.append("(?:")
            else:
                segments.append(match[0])

        pattern = "".join(segments)
        flags = "".join(
            [value for flag, value in self._FLAGS.items() if expression.flags & flag]
        )
        if flags:
            pattern = f"(?{flags:s}:{pattern:s})"

        return f"(?>{pattern:s})", groups

    def _TranslateSearch(self, grammar):
        """Translates a grammar into the pattern of the search expression.

        A match is tried at every offset, which takes quadratic time for a long
        sequence of the same characters. Hence do not try an offset if the preceding
        character is whitespace that would be skipped or is part of the same word,
        since the result is the same as that of the preceding offset.

        Args:
          grammar (pyparsing.ParserElement): grammar.

        Returns:
          str: regular expression pattern.

        Raises:
          UnsupportedGrammar: if the grammar is not supported.
        """
        # Check the grammar as a whole.
        self._TranslateElement(grammar, False)

        elements = [grammar]
        if isinstance(grammar, pyparsing.MatchFirst):
            elements = grammar.exprs

        grammar_whitespace = self._GetWhitespacePattern(grammar.whiteChars)

        patterns = []
        for element in elements:
            pattern, _ = self._TranslateElement(element, False)

            word = element
            while isinstance(
                word,
                (pyparsing.And, pyparsing.Combine, pyparsing.Group, pyparsing.Suppress),
            ):
                word = word.exprs[0] if isinstance(word, pyparsing.And) else word.expr

            if (
                isinstance(word, pyparsing.Word)
                and word.minLen == 1
                and not word.maxSpecified
                and word.maxLen > 1
                and not word.asKeyword
                and word.initChars <= word.bodyChars
                and not word.initChars & (element.whiteChars | grammar.whiteChars)
            ):
                whitespace = ""
                if element.skipWhitespace:
                    whitespace = self._GetWhitespacePattern(element.whiteChars)

                character_set = self._GetCharacterSetPattern(word.initChars)
                pattern = f"{whitespace:s}(?<!{character_set:s}){pattern:s}"

            # Pyparsing skips the whitespace of the grammar before it tries a match.
            pattern = f"{grammar_whitespace:s}{pattern:s}"

            characters = self._GetSkippedWhitespace(element)
            if not characters >= grammar.whiteChars:
                characters = grammar.whiteChars

            if characters:
                character_set = self._GetCharacterSetPattern(characters)
                pattern = f"(?<!{character_set:s}){pattern:s}"

            patterns.append(pattern)

        pattern = "|".join(patterns)
        return f"(?:{pattern:s})"

    def _TranslateSkipTo(self, element, create_tokens):
        """Translates the text up to an element."""
        if element.includeMatch or element.ignorer.ignoreExprs:
            raise UnsupportedGrammar(f"Unsupported element: {element!s}")

        pattern = self._TranslatePredicate(element.expr, skip_whitespace=False)
        if element.failOn:
            # Note that pyparsing also uses the text up to a match of failOn.
            fail_on_pattern = self._TranslatePredicate(element.failOn)
            pattern = f"{fail_on_pattern:s}|{pattern:s}"

        return self._TranslateText(
            element, f"(?>(?s:.)*?(?={pattern:s}))", create_tokens
        )

    def _TranslateSuppress(self, element, create_tokens):
        """Translates an element of which the tokens are ignored."""
        # The parse actions still need to be called since they can reject a match.
        if create_tokens and self._HasChoice(element):
            return self._TranslateParsedElement(element)

        return self._TranslateElement(element.expr, False, skip_whitespace=False)

    def _TranslateWhite(self, element, create_tokens):
        """Translates whitespace that is not skipped."""
        character_set = self._GetCharacterSetPattern(element.matchWhite)
        repeat = self._GetRepeatPattern(element.minLen, element.maxLen)
        return self._TranslateText(
            element, f"{character_set:s}{repeat:s}", create_tokens
        )

    def _TranslateWord(self, element, create_tokens):
        """Translates a word."""
        # Pyparsing has no regular expression if a word can contain a space.
        expression = getattr(element, "re", None)
        if expression:
            pattern, _ = self._TranslateRegularExpression(expression, False)
            return self._TranslateText(element, pattern, create_tokens)

        if element.asKeyword:
            raise UnsupportedGrammar(f"Unsupported element: {element!s}")

        initial_character_set = self._GetCharacterSetPattern(element.initChars)
        character_set = self._GetCharacterSetPattern(element.bodyChars)
        repeat = self._GetRepeatPattern(element.minLen - 1, element.maxLen - 1)
        pattern = f"{initial_character_set:s}{character_set:s}{repeat:s}"
        if element.maxSpecified:
            pattern = f"{pattern:s}(?!{character_set:s})"

        return self._TranslateText(element, pattern, create_tokens)

    def FindOffset(self, string, first_line_only=False):
        """Finds the offset from where the grammar could match.

        Args:
          string (str): string.
          first_line_only (Optional[bool]): True if the match should start on
              the first line of the string.

        Returns:
          int: offset before which pyparsing will not find a match or None if
              pyparsing will not find a match at all.
        """
        if first_line_only:
            match = self._line_search_expression.match(string)
            return match.start(1) if match else None

        match = self._search_expression.search(string)
        return match.start() if match else None

    def Match(self, string, offset=0):
        """Matches the grammar at a specific offset of a string.

        Args:
          string (str): string.
          offset (Optional[int]): offset of the match or the whitespace before it.

        Returns:
          tuple[pyparsing.ParseResults, int, int]: parsed tokens, start and end
              offset, which are the same as those of a result of
              pyparsing.ParserElement.scan_string(), or None if not available.
        """
        if not self._match_expression:
            return None

        match = self._match_expression.match(string, offset)

        # Pyparsing can set the end offset past the end of the string and ignores
        # an empty match, hence leave these to pyparsing.
        if not match or match.end() in (offset, len(string)):
            return None

        try:
            results = self._CreateParseResults(match, self._get_tokens)
        except Exception:  # pylint: disable=broad-except
            # Pyparsing determines how an error in a parse action is handled.
            return None

        return results, match.start(1), match.end()

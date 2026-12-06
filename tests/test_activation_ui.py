import unittest
from unittest.mock import Mock, patch

import panelless


class FakeText:
    def __init__(self, value="existing code"):
        self.value = value
        self.focused = False

    def delete(self, _start, _end):
        self.value = ""

    def insert(self, _index, value):
        self.value = value

    def focus_set(self):
        self.focused = True


class ActivationCodePasteTests(unittest.TestCase):
    def test_paste_replaces_activation_code_and_focuses_field(self):
        window = panelless.App.__new__(panelless.App)
        window.language = "en"
        window.activation_code = FakeText()
        window.clipboard_get = Mock(return_value="  PL1.example.code \n")

        result = panelless.App.paste_activation_code(window, object())

        self.assertEqual(window.activation_code.value, "PL1.example.code")
        self.assertTrue(window.activation_code.focused)
        self.assertEqual(result, "break")

    def test_unavailable_clipboard_keeps_existing_code_and_reports_error(self):
        window = panelless.App.__new__(panelless.App)
        window.language = "en"
        window.activation_code = FakeText()
        window.clipboard_get = Mock(side_effect=panelless.tk.TclError("clipboard unavailable"))
        with patch.object(panelless.messagebox, "showerror") as showerror:
            panelless.App.paste_activation_code(window)

        self.assertEqual(window.activation_code.value, "existing code")
        showerror.assert_called_once()


if __name__ == "__main__":
    unittest.main()

import json
import unittest

from studio.planning import navigation_evidence


class NavigationEvidenceTests(unittest.TestCase):
    def test_icon_only_gesture_and_paged_editor_are_visible_to_planner(self):
        source = """
Widget build(BuildContext context) => Column(children: [
  GestureDetector(
    onTap: _openImport,
    child: Container(child: const Icon(Icons.add)),
  ),
  const Text('Add photo'),
  PageView(children: [Info(), Style(), Brightness()]),
]);
"""
        controls = navigation_evidence(source, ["Add photo"])["controls"]
        self.assertEqual([control["widget"] for control in controls], ["GestureDetector", "PageView"])
        self.assertEqual(controls[0]["icon"], "icon:add")
        self.assertEqual(controls[0]["onTap"], "_openImport")
        self.assertNotIn("label", controls[0])

    def test_control_handler_connects_system_picker_to_real_destination(self):
        source = """
Widget build(BuildContext context) {
  return _buildFunctionButton(
    label: 'Album Selection',
    onTap: () => _handleAlbumSelection(context),
  );
}
Future<void> _handleAlbumSelection(BuildContext context) async {
  // Ignore fake navigation in comments: Navigator.push(ConfusingPage());
  final secret = 'internal-service-value';
  final photos = await picker.pickMultiImage();
  if (photos.isNotEmpty && context.mounted) {
    Navigator.of(context).push(
      MaterialPageRoute(builder: (context) => PreviewPage(photos)),
    );
  }
}
"""
        result = navigation_evidence(source, ["Album Selection"])
        control, = result["controls"]
        self.assertEqual(control["label"], "Album Selection")
        handler, = result["handlers"]
        self.assertEqual(control["onTap"], handler["handler"])
        self.assertEqual(handler["pickers"], ["pickMultiImage"])
        self.assertEqual(handler["destinations"], [{"page":"PreviewPage"}])
        self.assertEqual(handler["conditions"], ["photos.isNotEmpty && context.mounted"])
        evidence = json.dumps(result)
        self.assertNotIn("ConfusingPage", evidence)
        self.assertNotIn("internal-service-value", evidence)

    def test_checkbox_is_distinct_from_consent_copy_and_same_route_has_a_guard(self):
        source = """
Widget build(BuildContext context) {
  return Row(children: [
    Checkbox(value: _isAgreed, onChanged: (value) { _isAgreed = value; }),
    RichText(text: TextSpan(text: 'I agree to the ')),
    ElevatedButton(onPressed: _handleAgree, child: const Text('Continue')),
  ]);
}
void _handleAgree() {
  if (!_isAgreed) { return; }
  Navigator.of(context).pushReplacement(
    PageRouteBuilder(pageBuilder: (context, animation, child) =>
      hasAgreed ? const HomePage() : const AgreementPage()),
  );
}
"""
        result = navigation_evidence(source, ["I agree to the ", "Continue"])
        checkbox, span, button = result["controls"]
        self.assertEqual((checkbox["widget"], checkbox["state"]), ("Checkbox", "_isAgreed"))
        self.assertEqual((span["widget"], span["label"]), ("TextSpan", "I agree to the "))
        self.assertNotIn("onTap", span)
        handler, = result["handlers"]
        self.assertEqual(button["onPressed"], handler["handler"])
        self.assertEqual(handler["conditions"], ["!_isAgreed"])
        self.assertEqual(handler["destinations"],
                         [{"page":"HomePage", "when_true":"hasAgreed", "else_page":"AgreementPage"}])

"""Bootstrap defaults must not override operator kill switches or enable debug jobs."""
import json
import os
from pathlib import Path
import runpy
import unittest
from unittest.mock import mock_open, patch

SOURCE = Path(__file__).resolve().parents[1] / 'api/shared/config.py'
FLAGS = (
    'automation_processing_enabled', 'automation_triggers_enabled',
    'automation_trigger_emission_enabled', 'automation_segment_trigger_baseline_enabled',
    'automation_segment_trigger_diff_enabled',
)


class AutomationDefaultsTests(unittest.TestCase):
    def bootstrap(self, environment=None, config=None):
        with patch.dict(os.environ, environment or {}, clear=True), \
                patch('os.path.isfile', return_value=config is not None), \
                patch('builtins.open', mock_open(read_data=json.dumps(config or {}))):
            runpy.run_path(str(SOURCE))
            return dict(os.environ)

    def test_missing_configuration_enables_production_processing(self):
        environment = self.bootstrap()
        self.assertTrue(all(environment[flag] == 'true' for flag in FLAGS))

    def test_explicit_environment_opt_out_is_preserved(self):
        for flag in FLAGS:
            for value in ('false', '0', 'off', ''):
                with self.subTest(flag=flag, value=value):
                    self.assertEqual(self.bootstrap({flag: value})[flag], value)

    def test_app_configuration_can_turn_off_each_feature(self):
        for flag in FLAGS:
            with self.subTest(flag=flag):
                self.assertEqual(self.bootstrap(config={'app': {flag: False}})[flag], 'False')

    def test_app_config_keeps_existing_precedence_over_environment(self):
        environment = self.bootstrap({FLAGS[0]: 'true'}, {'app': {FLAGS[0]: 'false'}})
        self.assertEqual(environment[FLAGS[0]], 'false')

    def test_debug_events_and_history_deletion_remain_opt_in(self):
        environment = self.bootstrap()
        self.assertNotIn('automation_trigger_manual_events_enabled', environment)
        self.assertNotIn('automation_retention_cleanup_enabled', environment)

    def test_no_customer_or_automation_state_is_created(self):
        environment = self.bootstrap()
        self.assertEqual(set(environment), set(FLAGS))


if __name__ == '__main__':
    unittest.main()

"""No-network provider contract checks."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from src.llm_client import LLMClient


class TestLLMClient(unittest.TestCase):
    def test_final_text_usage_no_storage_or_secret_in_records(self):
        key = 'test-private-credential-1234'
        client = LLMClient(api_key=key)
        response = SimpleNamespace(status='completed', output_text='Generated text',
                                   usage=SimpleNamespace(model_dump=lambda: {'input_tokens': 10}))
        client.client = SimpleNamespace(responses=SimpleNamespace(create=Mock(return_value=response)))
        self.assertEqual(client.generate('Prompt ' + key), 'Generated text')
        args = client.client.responses.create.call_args.kwargs
        self.assertFalse(args['store'])
        self.assertEqual(args['max_output_tokens'], 4000)
        self.assertNotIn(key, json.dumps(client.history))

    def test_provider_errors_do_not_leak_and_are_not_retried(self):
        key = 'test-private-credential-1234'
        client = LLMClient(api_key=key)
        create = Mock(side_effect=RuntimeError('Error contains ' + key))
        client.client = SimpleNamespace(responses=SimpleNamespace(create=create))
        with self.assertRaises(RuntimeError) as error:
            client.generate('Generate')
        self.assertNotIn(key, str(error.exception))
        self.assertNotIn(key, json.dumps(client.history))
        self.assertEqual(create.call_count, 1)

    def test_incomplete_response_is_not_used_as_valid_code(self):
        client = LLMClient(api_key='test-key')
        response = SimpleNamespace(status='incomplete', output_text='partial code', usage=None)
        client.client = SimpleNamespace(responses=SimpleNamespace(create=Mock(return_value=response)))
        with self.assertRaises(RuntimeError):
            client.generate('Generate')


    def test_pattern_schema_is_sent_to_responses_without_extra_requests(self):
        client=LLMClient(api_key='test-key')
        response=SimpleNamespace(status='completed',output_text='{"patterns":[]}',usage=None)
        create=Mock(return_value=response)
        client.client=SimpleNamespace(responses=SimpleNamespace(create=create))
        schema={'type':'object','properties':{'patterns':{'type':'array','items':{'type':'integer'}}},'required':['patterns'],'additionalProperties':False}
        client.generate('Return JSON',response_schema=schema)
        self.assertEqual(create.call_count,1)
        self.assertEqual(create.call_args.kwargs['text']['format']['schema'],schema)
        self.assertTrue(create.call_args.kwargs['text']['format']['strict'])


if __name__ == '__main__':
    unittest.main()

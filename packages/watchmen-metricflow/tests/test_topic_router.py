import asyncio
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _metric_test_base import console_principal
from watchmen_metricflow.router import topic_router
from watchmen_model.admin import Topic, TopicType


class TestSemanticModelTopicList(unittest.TestCase):
    def _list_topics(self, topics):
        principal = console_principal()
        service = mock.MagicMock()
        service.find_all.return_value = topics
        with mock.patch.object(topic_router, 'get_topic_service', return_value=service), \
                mock.patch.object(topic_router, 'trans_readonly', side_effect=lambda svc, action: action()):
            return asyncio.run(topic_router.get_topic_list(principal))

    def test_aggr_prefixed_topics_are_included_case_insensitively(self):
        result = self._list_topics([
            Topic(topicId='1', name='aggr_sales', type=TopicType.AGGREGATE),
            Topic(topicId='2', name='AGGR_FINANCE', type=TopicType.AGGREGATE),
            Topic(topicId='3', name='raw_sales', type=TopicType.RAW),
        ])
        self.assertEqual([item.topic.name for item in result], ['aggr_sales', 'AGGR_FINANCE'])

    def test_mat_prefixed_topics_are_included_case_insensitively(self):
        result = self._list_topics([
            Topic(topicId='1', name='mat_sales', type=TopicType.AGGREGATE),
            Topic(topicId='2', name='MAT_FINANCE', type=TopicType.AGGREGATE),
            Topic(topicId='3', name='materialized_sales', type=TopicType.AGGREGATE),
        ])
        self.assertEqual([item.topic.name for item in result], ['mat_sales', 'MAT_FINANCE'])

    def test_existing_dm_and_meta_topics_remain_included(self):
        result = self._list_topics([
            Topic(topicId='1', name='dm_sales', type=TopicType.DISTINCT),
            Topic(topicId='2', name='sales_datamart_daily', type=TopicType.DISTINCT),
            Topic(topicId='3', name='metadata', type=TopicType.META),
            Topic(topicId='4', name='raw_sales', type=TopicType.RAW),
        ])
        self.assertEqual(
            [item.topic.name for item in result], ['dm_sales', 'sales_datamart_daily', 'metadata'])


if __name__ == '__main__':
    unittest.main()

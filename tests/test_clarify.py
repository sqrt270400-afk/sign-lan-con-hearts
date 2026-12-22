"""Regression tests for the on-device clarification turn and its local review."""
import unittest
from app import copilot as c


class TestClarify(unittest.TestCase):
    original = '对方只写了“明天，带，卡”，怎么问清楚是哪一种卡？'
    old = '您说的“对方”，具体指哪位？'

    def test_preserves_good_generation(self):
        text = '您说的“卡”，具体是哪一种？'
        answer, source = c.review(self.original, text, 'clarify')
        self.assertEqual(answer, text)
        self.assertIn('模型生成', source)

    def test_drop_spurious_person_question(self):
        for noun in ('卡', '证件', '材料', '证明文件'):
            q = f'他让我去那边，怎么问需要哪一种{noun}呢？'
            answer, source = c.review(q, self.old, 'clarify')
            self.assertIn(noun, answer)
            self.assertNotIn('哪位', answer)
            self.assertIn('本地', source)

    def test_role_follows_topic_not_old_answer(self):
        history = [(self.original, self.old), ('患者','您说的“患者”，具体是哪位？')]
        for word in ('患者', '对方是患者', '医生', '对方'):
            request, target, detail = c.clarification_context(word, history)
            self.assertEqual((request, target, detail), (self.original, '卡', word))
            text, _ = c.review(request, self.old, 'clarify', target=target, detail=detail)
            self.assertIn('卡', text)
            self.assertNotIn('哪位', text)

    def test_new_topic_reset_and_no_history(self):
        old = [(self.original, self.old)]
        self.assertEqual(c.clarification_context('患者', []), ('患者','',''))
        self.assertEqual(c.clarification_context('明天几点？', old)[1], '')
        self.assertEqual(c.clarification_context('患者', old+[('地点是哪儿？', '请写下地址。')])[1], '')
        self.assertEqual(c.clarification_context('患者', old+[('患者','')]*3)[1], '')
        self.assertEqual(c.clarification_context('需要哪一份材料？', old)[1], '材料')
        self.assertNotIn('哪位', c.review('患者', self.old, 'clarify')[0])

    def test_person_question_still_allowed(self):
        raw = '这里的“他”指的是哪位？'
        self.assertEqual(c.review('他说要找他，这个他是谁？', raw, 'clarify')[0], raw)

    def test_does_not_erase_valid_time_or_place(self):
        for question, expected in (
            ('对方说明天见，怎么问几点？', '请问明天几点见？'),
            ('她让我过去，怎么问具体地址？', '能把地址写给我吗？'),
        ):
            self.assertEqual(c.review(question, expected, 'clarify')[0], expected)

    def test_explicit_value_is_confirmed_not_guessed(self):
        hist = [(self.original, self.old)]
        request,target,detail = c.clarification_context('是医保卡', hist)
        text, source = c.review(request, self.old, 'clarify', target=target,detail=detail)
        self.assertIn('医保卡', text)
        self.assertIn('本地', source)
        self.assertTrue(text.endswith('？'))
        self.assertNotIn('医保卡', c.review(self.original, self.old, 'clarify')[0])

    def test_an_already_shown_question_is_not_repeated(self):
        raw = '您说的“卡”，具体是哪一种？'
        text, source = c.review(self.original, raw, 'clarify', previous=[raw])
        self.assertNotEqual(raw, text)
        self.assertIn('全名', text)
        self.assertIn('本地', source)


if __name__=='__main__':
    unittest.main()

# SPDX-License-Identifier: GPL-3.0-or-later
"""Finishing a WhatsApp Status that reached only part of its audience (--resume-id)."""
from argparse import Namespace
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent / 'lib'))
import broadcast_story
from pmlib import PMError

RESUMED = '3EB0C0FFEE0123456789AB'
PEOPLE = ['593000000001@s.whatsapp.net', '593000000002@s.whatsapp.net']


def arguments(**values):
    base = dict(text='Synthetic caption', image=None, video=None, bg='#128C7E', font=1,
                to_file=None, resume_id=None)
    base.update(values)
    return Namespace(**base)


class ResumeTests(unittest.TestCase):
    def test_resume_needs_a_whatsapp_id_and_the_people_it_missed(self):
        broadcast_story.check_resume(arguments())
        broadcast_story.check_resume(arguments(resume_id=RESUMED, to_file='status-retry.txt'))
        broadcast_story.check_resume(arguments(resume_id='A5C0FFEE00112233445566778899AABB', to_file='retry.txt'))
        for bad in (RESUMED.lower(), '3EB0', '3EB0-C0FF', RESUMED + ' '):
            with self.subTest(bad=bad), self.assertRaisesRegex(PMError, 'message id'):
                broadcast_story.check_resume(arguments(resume_id=bad, to_file='retry.txt'))
        with self.assertRaisesRegex(PMError, '--to-file'):
            broadcast_story.check_resume(arguments(resume_id=RESUMED))

    def test_a_resumed_status_asks_evolution_for_its_existing_id(self):
        video = broadcast_story.build_payload(arguments(video='clip.mp4', resume_id=RESUMED), '/media/whatsapp/clip.mp4', PEOPLE)
        self.assertEqual(video, {'type': 'video', 'content': '/media/whatsapp/clip.mp4', 'statusJidList': PEOPLE,
                                 'caption': 'Synthetic caption', 'messageId': RESUMED})
        text = broadcast_story.build_payload(arguments(resume_id=RESUMED), None, PEOPLE)
        self.assertEqual(text['messageId'], RESUMED)
        self.assertEqual(text['type'], 'text')

    def test_an_ordinary_status_lets_whatsapp_choose_the_id(self):
        payload = broadcast_story.build_payload(arguments(image='photo.jpg'), '/media/whatsapp/photo.jpg', PEOPLE)
        self.assertNotIn('messageId', payload)
        self.assertEqual(payload['type'], 'image')

    def test_resume_requires_both_status_patches_in_evolution(self):
        self.assertEqual(broadcast_story.RESUME_PATCHES, ('/*pm-status-batches*/', '/*pm-status-resume*/'))
        patches = (Path(__file__).resolve().parent.parent / 'patches/evolution/status-receipts.js').read_text()
        for mark in broadcast_story.RESUME_PATCHES:
            self.assertIn('mark: "%s"' % mark, patches)


if __name__ == '__main__':
    unittest.main()

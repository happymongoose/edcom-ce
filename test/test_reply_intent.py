import unittest
from email.message import EmailMessage
from api.reply_intent import classify, classify_text

class TestReplyIntent(unittest.TestCase):
    def test_all_agreed_phrases_with_courtesy_case_and_punctuation(self):
        phrases=['unsubscribe','unsubscribe me','please unsubscribe me','opt out','opt-out','I want to opt out',
            'Remove me from your mailing list','Take me off your mailing list','Remove me from your email list',
            'Please remove my email address','Stop emailing me','Stop sending me emails',"Don’t email me again",
            'Do not contact me again','No more emails',"I don’t want any more emails",'I no longer wish to receive your emails',
            'Cancel my email subscription','Could you please unsubscribe me','Please unsubscribe me from your email list',
            'stop sending me e-mails']
        for phrase in phrases:
            with self.subTest(phrase=phrase):self.assertEqual(classify_text('Thanks, '+phrase.upper()+'!')['reply_intent'],'unsubscribe')
    def test_negations_discussion_and_conflicts_are_never_auto_unsubscribed(self):
        for text in ["don't unsubscribe me",'do not opt me out','please do not unsubscribe me','Keep me subscribed',
            'I was accidentally unsubscribed','how do I unsubscribe?','your unsubscribe link is broken',
            'I clicked unsubscribe by accident','I do not want to unsubscribe','do not remove me. Unsubscribe me.',
            'They told me to unsubscribe',"Please say 'unsubscribe'",'If I unsubscribe will I lose access?']:
            with self.subTest(text=text):self.assertNotEqual(classify_text(text)['reply_intent'],'unsubscribe')
    def test_ambiguous_phrases_require_review(self):
        for text in ['Stop','Remove me','Not interested','No thanks','Leave me alone','Cancel','Delete my details']:
            with self.subTest(text=text):self.assertEqual(classify_text(text)['reply_intent'],'review')
    def test_quotes_and_signatures_do_not_unsubscribe(self):
        for text in ['YES\n> Unsubscribe','YES\nOn Friday Sarah wrote:\nUnsubscribe','Thanks for your help\n-- \nUnsubscribe',
            'No thanks\n-----Original Message-----\nPlease unsubscribe me','Hello\nSent from my iPhone\nUnsubscribe']:
            self.assertNotEqual(classify_text(text)['reply_intent'],'unsubscribe')
        self.assertEqual(classify_text('Hi Sarah,\nPlease unsubscribe me.\nThanks,\nSimon')['reply_intent'],'unsubscribe')
    def raw(self,text=None,html=None):
        message=EmailMessage()
        if text is not None:message.set_content(text)
        if html is not None:
            if text is not None:message.add_alternative(html,subtype='html')
            else:message.set_content(html,subtype='html')
        return message.as_bytes()
    def test_html_quotes_hidden_content_and_signatures(self):
        for html in ['<p>YES</p><blockquote>Unsubscribe</blockquote>',
            '<div>YES</div><div class="gmail_quote">Please unsubscribe me</div>',
            '<p>YES</p><div id="divRplyFwdMsg">From: Sarah</div><p>Unsubscribe</p>',
            '<p>YES</p><div class="gmail_signature">Unsubscribe</div>',
            '<p>YES</p><div style="display:none">Unsubscribe</div>']:
            self.assertNotEqual(classify(self.raw(html=html))['reply_intent'],'unsubscribe')
        self.assertEqual(classify(self.raw(html='<p>Please <b>unsubscribe</b> me.</p>'))['reply_intent'],'unsubscribe')
    def test_mime_alternatives_must_agree_and_attachments_are_not_commands(self):
        self.assertEqual(classify(self.raw('Unsubscribe','<p>Unsubscribe</p>'))['reply_intent'],'unsubscribe')
        self.assertEqual(classify(self.raw('Unsubscribe',"<p>Don't unsubscribe me</p>"))['reply_intent'],'review')
        message=EmailMessage();message.set_content('YES');message.add_attachment(b'Unsubscribe',maintype='text',subtype='plain',filename='old.txt')
        self.assertEqual(classify(message.as_bytes())['reply_intent'],'ordinary')
    def test_large_body_is_reviewed_not_matched_from_a_truncated_prefix(self):
        self.assertEqual(classify(self.raw('Unsubscribe\n'+'x'*300000))['reply_intent'],'review')

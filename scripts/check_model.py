"""
Check that the configured model answers and can call the agent's tool, before
running the demo or the eval. Reads `.env`; never prints the key.

    python scripts/check_model.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ops import agent, env  # noqa: E402

HINTS = {
    401: 'The key was refused. Check it is a model API key (DashScope keys start with sk-), and that the '
         'provider matches where it was made: qwen for the China site, qwen-intl for the international one.',
    403: 'The key has no access to this model. Try another SOUTHFIELD_MODEL, or enable the model in the console.',
    404: 'Wrong base URL or model name.',
    429: 'Rate limit or no balance left on the account.',
}


def main():
    env.load()
    brain = agent.make_brain()
    if brain.name == 'scripted':
        print('No model configured: set SOUTHFIELD_PROVIDER and SOUTHFIELD_API_KEY in .env (see README).')
        return 1
    where = getattr(brain, 'url', 'Anthropic API')
    print('Provider: %s  Model: %s  Endpoint: %s' % (os.environ.get('SOUTHFIELD_PROVIDER') or 'anthropic',
                                                     brain.label, where))
    messages = [{'role': 'user', 'content': 'How many orders are open right now?'}]
    t = time.time()
    try:
        blocks, stop = brain.respond(messages, lang='en')
    except Exception as e:
        print('FAILED: %s' % e)
        code = next((c for c in HINTS if 'HTTP %d' % c in str(e)), None)
        if code:
            print('Hint: ' + HINTS[code])
        return 1
    uses = [b for b in blocks if b.get('type') == 'tool_use']
    print('Answered in %.1fs, stop reason: %s' % (time.time() - t, stop))
    if uses:
        print('Tool call OK: %s' % uses[0]['input'].get('command'))
        return 0
    print('The model answered but did not call the tool: %s' % ' '.join(b.get('text', '') for b in blocks)[:200])
    return 2


if __name__ == '__main__':
    sys.exit(main())

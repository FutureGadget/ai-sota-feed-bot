// Reader-facing email copy, config/email/<code>.json (shared with
// publish/email_copy.py). The Worker bundles only static imports, so a new
// language adds its line here; tests/test_email_copy.mjs fails until it does.
import en from '../config/email/en.json' with { type: 'json' };
import ko from '../config/email/ko.json' with { type: 'json' };
import ru from '../config/email/ru.json' with { type: 'json' };
import zhTw from '../config/email/zh-tw.json' with { type: 'json' };

export const EMAIL_COPY = { en, ko, ru, 'zh-tw': zhTw };

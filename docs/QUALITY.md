# Non-functional requirements

What the website must be, besides what it must do. "Test" names a function in `tests/test_app.py`.

| Quality | Requirement | How it is met | How it was checked |
|---|---|---|---|
| Security | Nobody can read a password | Only a one-way hash is saved | `generate_password_hash` in `common/auth.py` |
| Security | Guessing a password is slow | 8 wrong tries lock the address for a while | sign-in limit test |
| Security | A forgotten password can be replaced safely | An emailed link that works once, for 30 minutes. The page never says whether an address has a shop | `test_password_reset_by_email`, `test_old_reset_link_is_refused` |
| Security | A forgotten browser does not stay open | Signed out after 2 hours without use. A new password signs out other browsers | `test_signed_out_after_two_hours_without_use`, `test_changing_the_password_keeps_this_browser_only` |
| Security | Foreign scripts and faked forms are refused | A token in every form, and browser rules in `common/core.py` | `test_browser_rules_are_sent_with_every_page` |
| Privacy | A shop sees only its own records | Every question to the database is limited to the owner | `test_one_command_makes_six_separate_shops`, `test_search_finds_only_this_shops_records` |
| Privacy | The owner knows that images go to an outside service, and can stop it | A note at every upload, and a switch in Settings | `test_images_are_read_online_and_the_owner_is_told` |
| Privacy | The admin cannot open a shop's records on the website | The admin page shows counts only | `test_admin_sees_counts_and_can_pause_a_shop` |
| Speed | Pages stay quick in a busy shop | Orders are loaded once for each page; long lists are split into pages | `test_home_and_reports_stay_quick_in_a_busy_shop`, and the table below |
| Reliability | Records can be brought back | Backup and restore, and a reminder on Home after 7 days | `test_backup_reminder` |
| Reliability | It works the same on a laptop and online | All tests also run on PostgreSQL on GitHub | `.github/workflows/tests.yml` |
| Ease of use | It can be used with a screen reader | Every box has a name, every page one main title | `test_every_box_has_a_name_for_screen_readers` |
| Ease of use | Text is easy to read | Contrast of at least 4.5 to 1 (WCAG AA) for the main colours | `test_text_is_dark_enough_to_read` |
| Easy to maintain | A change that breaks something is noticed | The tests run after every push | the Actions page on GitHub |

## Speed, measured

One shop with 2,000 orders, 28 December 2026, on one laptop with a local database. Online it will be slower, because every question travels to the database.

| Page | Before | After | Questions to the database |
|---|---|---|---|
| Home | 1,049 ms | 354 ms | 163, now 63 |
| Reports | 1,119 ms | 209 ms | 128, now 44 |
| Matching | 590 ms | 375 ms | 31 |
| Customers | 207 ms | 27 ms | 19, now 8 |

## Not proven yet

- A real Neon database, and the website on Render.
- The password email through Brevo to a real inbox.
- Real payment screenshots and a real Google Form.
- Many owners at the same moment.

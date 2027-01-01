import subprocess, sys
H, I, P = 'helper/xvs_host.py', 'helper/install.sh', 'helper/install.ps1'
U, R, W, L = 'tests.test_host.UnitTest.test_', 'tests.test_host.HostProcessTest.test_', 'tests.test_install_windows.WindowsInstallTest.test_', 'tests.test_install_linux.LinuxInstallTest.test_'
DOWNLOADS = (H, "os.path.join(downloads_folder(), 'Tape Deck')", "os.path.expanduser('~/Downloads/Tape Deck')", R+'videos_go_to_this_persons_own_downloads')
WIN = [DOWNLOADS,
 (H, "take_turn('record') or contextlib.nullcontext()", "contextlib.nullcontext()", U+'tabs_that_save_at_the_same_moment_lose_no_record'),
 (H, "take_turn('record') or contextlib.nullcontext()", "contextlib.nullcontext()", U+'records_written_at_the_same_moment_are_all_kept'),
 (P, "-ne 'FullLanguage'", "-eq 'None'", W+'a_computer_that_limits_powershell_is_told_so'),
 (P, "if ($try -eq 5)", "if ($try -eq 1)", W+'a_run_bat_in_use_for_a_moment_is_no_problem'),
 (P, '    Remove-Item -LiteralPath "$from.old" -ErrorAction SilentlyContinue\n', "", W+'a_run_bat_in_use_for_a_moment_is_no_problem'),
 (P, "Wait a minute, then run this again.'", "'", W+'a_run_bat_in_use_stops_it_and_nothing_changes'),
 (P, "    $switched = $true\n", "", W+'two_installers_at_once_keep_each_others_copies'),
 (P, "'Run this again to finish.'", "'Nothing was changed.'", W+'a_failure_after_the_switch_keeps_the_new_copy'),
 (P, "    if ($new -and -not $switched) {", "    if ($new -and -not $finished) {", W+'a_failure_after_the_switch_keeps_the_new_copy'),
 (P, "    Install-Packages @('--force-reinstall', '--no-deps', 'yt-dlp')\n", "", W+'an_update_without_internet_does_not_claim_to_have_worked'),
 (P, "-Recurse -Force -ErrorAction SilentlyContinue\n    } catch { }", "-Recurse -Force\n    } catch { }", W+'a_copy_that_cannot_be_deleted_does_not_keep_the_others'),
 (P, "            Get-ChildItem -LiteralPath $runtime | Remove-Item -Recurse -Force\n", "            throw\n", W+'a_damaged_copy_is_replaced_by_a_fresh_one'),
 (P, "            Get-ChildItem -LiteralPath $runtime | Remove-Item -Recurse -Force\n", "", W+'a_damaged_copy_is_replaced_by_a_fresh_one'),
 (P, "    Copy-Item -LiteralPath \"$PSScriptRoot\\xvs_host.py\" -Destination $runtime\n", "", W+'registers_a_helper_chrome_can_start'),
 (P, "if (-not $failed) { $failed = 'Stopped.' }", "", W+'stopping_it_by_hand_cleans_up_and_does_not_blame_the_internet'),
]
NIX = [DOWNLOADS,
 (I, 'note snap/chromium', ': snap/chromium', L+'a_browser_that_cannot_start_helpers_is_not_called_ready'),
 (I, 'note .var/app/com.google.Chrome', ': ', L+'a_browser_that_cannot_start_helpers_is_not_called_ready'),
 (I, 'note .var/app/org.chromium.Chromium', ': ', L+'a_browser_that_cannot_start_helpers_is_not_called_ready'),
 (I, '[ ! -e "$chrome/Local State" ]', '[ ! -d "$chrome" ]', L+'a_browser_that_cannot_start_helpers_is_not_called_ready'),
 (I, '[ ! -e "$chrome/Local State" ] && ', '', L+'it_is_only_a_note_where_another_browser_works'),
 (I, '[ -z "$chromium" ] && ', '', L+'it_is_only_a_note_where_another_browser_works'),
 (I, ' && ! command -v google-chrome google-chrome-stable >/dev/null', '', L+'it_is_only_a_note_where_another_browser_works'),
 (I, '[ -z "$sealed" ] || echo "Note: $advice"', ':', L+'it_is_only_a_note_where_another_browser_works'),
 (I, '[ -z "$sealed" ] || echo "Note: $advice"', 'echo "Note: $advice"', L+'nothing_is_said_about_browsers_that_are_not_there'),
 (I, '    size="120 MB"\n', '', L+'says_how_much_it_downloads'),
] + ([(I, '[ -n "$in_use" ] && ', '', L+'a_computer_without_ps_is_no_problem'), (I, 'in_use="$(commands)" || true', 'in_use="$(commands)"', L+'a_computer_without_ps_is_no_problem')] if sys.platform == 'darwin'
     else [(I, 'elif command -v ps >/dev/null; then', 'elif true; then', L+'a_computer_without_ps_is_no_problem'), (I, 'tr \'\\0\' \' \'', 'tr -d /', L+'a_computer_without_ps_is_no_problem')])
ANY = []
missed = 0
for path, old, new, test in (WIN if sys.platform == 'win32' else NIX + ANY):
    with open(path, encoding='utf-8', newline='') as f:
        good = f.read()
    text = good.replace('\r\n', '\n')
    assert text.count(old) >= 1, (path, old)
    try:
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(text.replace(old, new))
        try:
            done = subprocess.run([sys.executable, '-W', 'ignore', '-m', 'unittest', test], capture_output=True, encoding='utf-8', errors='replace', timeout=60)
            noticed = done.returncode != 0 and 'Ran 1 test' in done.stderr
            why = ([l for l in done.stderr.splitlines() if 'Error' in l or 'Empty' in l] or ['?'])[-1]
        except subprocess.TimeoutExpired:
            noticed, why = True, 'hung'
    finally:
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(good)
    missed += not noticed
    print('noticed' if noticed else 'MISSED ', test.split('.test_')[1], '<-', repr(old[:50]), '|', why[:150], flush=True)
print('missed:', missed)

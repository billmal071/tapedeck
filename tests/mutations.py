"""Breaks the code in one place at a time and checks that the named tests notice."""
import subprocess, sys
H, P, S, I = 'helper/xvs_host.py', 'helper/install.ps1', 'extension/state.js', 'helper/install.sh'
U, R, W, L = 'tests.test_host.UnitTest.test_', 'tests.test_host.HostProcessTest.test_', 'tests.test_install_windows.WindowsInstallTest.test_', 'tests.test_install_linux.LinuxInstallTest.test_'
WIN = [
 (H, "encoding='utf-8', errors='replace',\n", "text=True, errors='replace',\n", R+'emoji_and_other_alphabets_in_file_names'),
 (H, "'-I', '-X', 'utf8', script", "'-I', script", R+'emoji_and_other_alphabets_in_file_names'),
 (H, "subprocess.CREATE_NO_WINDOW}", "0}", R+'yt_dlp_gets_no_window_of_its_own'),
 (H, "kernel.AssignProcessToJobObject(", "str(", R+'closing_stdin_also_ends_what_yt_dlp_started'),
 (H, "flags | os.O_BINARY", "flags", R+'a_saved_video_is_sent_back_in_pieces'),
 (H, "st_reparse_tag & 0x20000000", "st_reparse_tag & 0", R+'a_planted_symlink_is_not_followed'),
 (H, "st_reparse_tag & 0x20000000", "st_reparse_tag & 0", R+'a_symlinked_record_is_neither_read_nor_written'),
 (H, "st_reparse_tag & 0x20000000", "st_reparse_tag & 0", R+'only_videos_in_the_folder_can_be_read'),
 (H, r"re.search(r'[/\\:\x00]', name)", "name != os.path.basename(name)[:0] + name", R+'a_path_out_of_the_folder_is_refused_however_it_is_written'),
 (H, "return os.rename(path, target)", "return os.replace(path, target)", U+'many_renames_to_one_name_lose_nothing'),
 (H, "return os.rename(path, target)", "return os.replace(path, target)", R+'a_taken_name_never_overwrites'),
 (H, "    if WINDOWS:  # a whole path", "    if False:  # a whole path", U+'a_long_name_in_a_deep_folder_still_fits_in_a_windows_path'),
 (H, "with record_lock, os", "with os", U+'records_written_at_the_same_moment_are_all_kept'),
 (H, "turn.fileno() if os.utime in os.supports_fd else lock", "turn.fileno()", R+'a_reused_lock_counts_as_new'),
 (H, "        wait_for_turn(turn)\n", "", R+'the_same_post_is_never_downloaded_twice_at_once'),
 (H, "            found = path.value\n", "            pass\n", U+'windows_says_where_downloads_go'),
 (H, "os.startfile(out_dir)", "os.startfile(os.path.dirname(out_dir))", U+'windows_opens_only_the_videos_folder'),
 (H, "def main():\n", "def main():\n    msvcrt.setmode(0, os.O_TEXT)\n", R+'a_message_can_have_any_length'),
 (H, "def main():\n", "def main():\n    msvcrt.setmode(1, os.O_TEXT)\n", R+'a_message_can_have_any_length'),
 (P, ' & exit"', '"', W+'an_open_tape_deck_tab_survives_an_update'),
 (P, "        'cd /d \"%~dp0\"'\n", "", W+'a_program_in_the_folder_it_is_started_from_is_not_used'),
 (P, "        'set \"TAPE_DECK=%~dp0\"'\n", "", W+'two_copies_take_turns_with_one_post'),
 (P, "    $env:PIP_CONFIG_FILE = 'nul'\n", "", W+'an_update_downloads_python_only_once'),
 (P, "-ne $sum", "-eq 'x'", W+'a_download_that_was_tampered_with_is_refused'),
 (P,  " -and -not $running.Contains(\"\\$($_.Name)\\\")", "", W+'only_old_runtimes_that_nothing_uses_are_cleared_away'),
 (P, "AddHours(-1)", "AddHours(1)", W+'only_old_runtimes_that_nothing_uses_are_cleared_away'),
 (P, '        Remove-Item -LiteralPath "$app\\$new" -Recurse', '        #', W+'no_internet_leaves_an_earlier_install_working'),
 (P, '        Remove-Item -LiteralPath "$app\\$new" -Recurse', '        #', W+'stopping_it_by_hand_cleans_up_and_does_not_blame_the_internet'),
 (P, """ -and (Test-Program "$app\\$current\\python\\python.exe" @('-I', '-m', 'pip', '--version'))""", "", W+'a_damaged_python_is_downloaded_again'),
 (P, "ConvertTo-Json))", "ConvertTo-Json), [Text.Encoding]::ASCII)", W+'registers_a_helper_chrome_can_start'),
 (P, "-ItemType HardLink", "-ItemType HardLink -WhatIf", W+'registers_a_helper_chrome_can_start'),
 (P, "(Test-Program $python @('-I', '-c', 'import pyexpat'))", "$true", W+'an_update_that_does_not_run_is_not_used'),
 (P, "$build = 'aarch64-pc-windows-msvc'", "$build = 'x86_64-pc-windows-msvc'", W+'a_computer_with_an_arm_chip_gets_its_own_python'),
 (P, "'Tape Deck needs 64-bit Windows", "'Needs another Windows", W+'an_old_kind_of_computer_is_told_so'),
 (P, "-PathType Leaf", "-PathType Container", W+'a_file_in_the_way_of_the_videos_folder_stops_it'),
 (P, "imageio-ffmpeg\n    if ($LASTEXITCODE)", "imageio-ffmpeg\n    if ($false)", W+'a_failed_update_says_so_and_leaves_the_install_working'),
]
ANY = [
 (H, "'_' + name if DEVICES.match(name) else name", "name", U+'names_windows_gives_to_devices_are_changed_everywhere'),
 (H, r"re.sub(r'^[\s.]+|[\s.]+$', '', name.encode(errors='ignore').decode())", "name.encode(errors='ignore').decode().strip().lstrip('. ').strip()", U+'dots_and_spaces_at_the_ends_of_a_name_are_dropped_everywhere'),
 (H, ''':<>"|?*]+' if WINDOWS''', ''':]+' if WINDOWS''', U+'characters_only_windows_forbids_are_dropped_only_there'),
 (H, r"re.search(r'[/\\:\x00]', name)", "name != os.path.basename(name)", U+'only_a_bare_file_name_is_plain'),
 (H, "os.path.normpath(found) != os.path.normpath(home)", "True", U+'linux_says_where_downloads_go'),
 (H, "os.path.isabs(found) and ", "", U+'linux_says_where_downloads_go'),
 (H, "error='yt-dlp not found. Run the Tape Deck installer again.'", "error='yt-dlp not found.'", U+'a_missing_yt_dlp_says_what_to_do'),
]
NIX = [
 (H, "os.killpg(proc.pid, signal.SIGTERM)", "proc.terminate()", R+'closing_stdin_also_ends_what_yt_dlp_started'),
 (H, r"re.search(r'[/\\:\x00]', name)", "name != os.path.basename(name)", R+'a_path_out_of_the_folder_is_refused_however_it_is_written'),
 (I, 'if [ -d "${chromium:-}" ]; then', 'if [ -n "${chromium:-}" ]; then', L+'registers_with_chromium_only_where_it_is_used'),
 (I, 'chrome="${XDG_CONFIG_HOME:-$HOME/.config}', 'chrome="$HOME/.config', L+'settings_kept_in_another_folder_are_found'),
 (I, '      "$HOME" | "$HOME/") ;;\n', '', L+'a_downloads_setting_that_is_switched_off_means_the_usual_folder'),
 (I, 'downloads="$(xdg-user-dir DOWNLOAD)"', ':', L+'videos_go_where_this_person_keeps_downloads'),
 (I, 'elif command -v wget', 'elif false', L+'wget_is_used_where_there_is_no_curl'),
 (I, 'sudo apt install curl', 'x', L+'a_computer_that_cannot_download_says_what_to_install'),
]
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

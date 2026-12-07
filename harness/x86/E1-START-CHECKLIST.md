# E1 x86: step-by-step start guide (with deviation X2)

Keep this open on your phone. While the laptop is in Ubuntu, Claude can't see it or answer.

This takes **two Ubuntu boots in one sitting**:
- **Boot 1** applies X2: the Nvidia driver is switched off on every kernel.
- **Boot 2** starts E1.

In each boot you type two commands. The hotspot isn't needed any more.

## A. Before restarting (in Windows)

1. **Pi:** powered on and idle, Ethernet cable unplugged.
2. **Laptop:**
   - charger plugged in;
   - the UBUNTU-SERV stick plugged in;
   - the Seagate unplugged;
   - the iPhone's USB cable unplugged.
3. **Room:** set the way it stays all night (fan, AC, window). You'll be asked about them.
4. Close every app, including Claude.

## B. Boot 1: apply X2 (about 3 minutes)

5. Windows Start → Power → **Restart**. At the **ASUS logo**, tap **ESC** repeatedly.
6. Pick **ubuntu** with the arrow keys and press **Enter**. Don't pick "UEFI: KIOXIA…", which is
   the stick. If a second menu appears, press **Enter** on **Ubuntu**.
7. At the `login:` line, type your username and press Enter. Then type your password (it stays
   invisible) and press Enter. You'll see a line ending in **`$`**.
8. Type this and press Enter. It asks for your password again.

    ```
    sudo mount /dev/disk/by-label/UBUNTU-SERV /mnt
    ```

9. Type this and press Enter:

    ```
    sudo bash /mnt/rtx86/x86-x2-apply.sh
    ```

   - It shows `== 1.` to `== 4.`, three `ok:` lines (one per kernel), then **`== X2 APPLIED`**.
   - If any line starts with **`STOP:`**, photograph the screen and go to step 25.
10. Type this and press Enter:

    ```
    sudo reboot
    ```

## C. Boot 2: start E1

11. At the ASUS logo, tap **ESC** again and choose **ubuntu**, as in step 6. Without ESC, it goes to
    Windows; then just restart and try again.
12. Log in as in step 7.
13. Type the mount line again, as in step 8.
14. Type this and press Enter:

    ```
    sudo bash /mnt/rtx86/x86-restart.sh
    ```

15. It prints `== 1.` to `== 6.` by itself:
    - At `== 4.`: **`kexec-tools already installed`**.
    - At `== 5.`: it may wait about 1.5 minutes for the clock. That's fine without internet.
    - At `== 6.`: look for **`repo.tar: OK`**, then
      **`ok: this boot has 'module_blacklist=i915,nouveau transparent_hugepage=never' and nouveau is not loaded`**.
    - If it says **`STOP: this boot lacks …`** or **`STOP: nouveau is loaded`**, boot 1 didn't take.
      Photograph the screen and go to step 25.
16. `== 7. room state` asks three questions. Type the answer and press Enter after each:
    - fan: **on** or **off**
    - AC: **off**, or for example **on 24**
    - window: **open** or **closed**
17. At **`Press Enter to start.`**, press **Enter**.
18. The screen goes dark. With X2 it should show a `login:` line again within about a minute.
    **From here, don't touch the laptop and don't log in.** Leave the lid open.

## D. About 10–15 minutes after step 17: just look

19. Look at the screen without touching it:
    - **`*** RTX86 CHECK OK ***`**: the 30 runs have started, and a line
      `*** RTX86 run 1 of 30 … ***` appears for each run.
    - **`*** RTX86 CHECK FAILED … ***`**: nothing will run. Leave the laptop as it is and tell
      Claude in the morning.
    - **The screen still shows the old shutdown text** (no login line came back): the screen didn't
      survive the switch, but the check still runs. **Don't press anything.** Leave it, and tell
      Claude in the morning. It'll be in Windows if it worked.

## E. The end (about 13.5 hours after step 17)

20. The laptop copies the results to the stick and restarts into Windows by itself.
21. Open Claude and say **"E1 is done"**.
22. **If it stops on an Ubuntu installer screen** ("Try or Install Ubuntu Server") instead of
    Windows:
    - don't choose anything; the results are already on the stick;
    - press **Ctrl+Alt+Delete**, tap ESC at the ASUS logo, and choose **Windows Boot Manager**.
23. **If it's still in Ubuntu** about 15 hours after step 17, something stopped it. Don't press
    anything; tell Claude.

## If something goes wrong

24. **To stop the runs** (they finish at the next round boundary): log in, type
    `sudo touch /var/lib/rtstudy-x86/seq/STOP` and press Enter.
25. **To get back to Windows** (a STOP or an error before step 17): type `sudo reboot` and press
    Enter. It comes back in Windows. Then tell Claude what the photo shows.
26. **Never** run anything that touches the Windows, RESTORE or MYASUS partitions, and never flash
    either stick.

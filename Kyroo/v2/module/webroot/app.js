"use strict";
(() => {
    let english = false;
    const t = (id, en) => english ? en : id;
    const idNames = { stock: "Bawaan", battery: "Hemat", balanced: "Seimbang", performance: "Performa", eco: "Hemat+", custom: "Kustom" };
    let names = idNames;
    const host = window;
    const el = (id) => document.getElementById(id);
    const button = (id) => el(id);
    const input = (id) => el(id);
    function put(node, value) {
        if (node.textContent !== value)
            node.textContent = value;
    }
    const show = (id, value) => put(el(id), value);
    function make(tag, label = "") {
        const node = document.createElement(tag);
        if (label)
            node.textContent = label;
        return node;
    }
    const dash = "–";
    let info;
    let draft;
    let changing = false;
    let serial = 0;
    let toastId = 0;
    function toast(text) {
        show("message", text);
        el("message").hidden = false;
        clearTimeout(toastId);
        toastId = window.setTimeout(() => el("message").hidden = true, 5500);
    }
    const packageId = /^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$/;
    function validApps(ids) {
        return ids.length <= 16 && ids.join(",").length <= 2048 && ids.every(id => id.length <= 150 && packageId.test(id)) && new Set(ids).size === ids.length;
    }
    let queue = Promise.resolve();
    function request(op, args = []) {
        const result = queue.then(() => execute(op, args));
        queue = result.then(() => { }, () => { });
        return result;
    }
    function execute(op, args) {
        return new Promise((resolve, reject) => {
            if (!host.ksu?.exec)
                return reject(Error(t("Buka melalui KernelSU Manager.", "Open in KernelSU Manager.")));
            if (!args.every(s => /^[A-Za-z0-9_.,:-]+$/.test(s)))
                return reject(Error(t("Pilihan tidak valid.", "Invalid option.")));
            const name = "kyroo_" + Date.now() + "_" + (++serial);
            const limit = op === "sample" || op === "panel" ? 5000 : 20000;
            const timer = window.setTimeout(() => {
                delete host[name];
                reject(Error(t("KernelSU belum merespons. Periksa status sebelum mencoba lagi.", "KernelSU timed out. Check the status before trying again.")));
            }, limit);
            function cleanup() { clearTimeout(timer); delete host[name]; }
            host[name] = (code, out, err) => {
                cleanup();
                if (Number(code) !== 0) {
                    if (/sedang bekerja/i.test(err))
                        return reject(Error(t("KYRO sedang memproses setelan. Coba lagi.", "KYRO is busy. Try again.")));
                    if (op === "memory" && /swap aktif|swap menjadi aktif/i.test(err))
                        return reject(Error(t("Swap masih aktif atau statusnya belum jelas. Ukuran ZRAM tetap sama.", "Swap is active or its status is unclear. ZRAM size is unchanged.")));
                    if (op === "reset")
                        return reject(Error(t("Pemulihan belum selesai. Periksa profil dan swap di Monitor.", "Restore incomplete. Check your profile and swap in Monitor.")));
                    return reject(Error(t(err?.trim().slice(-260) || "Perintah ditolak. Periksa dukungan perangkat.", "Request failed. Check the module status and supported options.")));
                }
                try {
                    resolve(JSON.parse(out));
                }
                catch {
                    reject(Error(t("Data dari modul tidak terbaca.", "Could not read the module response.")));
                }
            };
            try {
                const command = ["/data/adb/ksu/bin/busybox", "sh", "/data/adb/modules/kyroo_13t/kyroo.sh", op, ...args].join(" ");
                host.ksu.exec(command, "{}", name);
            }
            catch (error) {
                cleanup();
                reject(error);
            }
        });
    }
    function dark(on) {
        document.documentElement.dataset.dark = String(on);
        el("theme").querySelector("use").setAttribute("href", on ? "#sun" : "#moon");
        el("theme").setAttribute("aria-label", on ? t("Pakai tema terang", "Use light theme") : t("Pakai tema gelap", "Use dark theme"));
    }
    dark(matchMedia("(prefers-color-scheme: dark)").matches);
    button("theme").onclick = () => dark(document.documentElement.dataset.dark !== "true");
    function tab(monitor) {
        el("settings").hidden = monitor;
        el("monitor").hidden = !monitor;
        el("prefs").setAttribute("aria-pressed", String(!monitor));
        el("live").setAttribute("aria-pressed", String(monitor));
        el("detail").replaceChildren();
        show("detail", monitor ? t("Pengaturan", "Settings") : t("Lihat monitor", "View monitor"));
        el("detail").append(arrow.cloneNode(true));
        if (monitor && previous)
            drawMonitor(previous, loads);
    }
    const arrow = el("detail").querySelector("svg");
    button("detail").onclick = () => tab(el("monitor").hidden);
    button("prefs").onclick = () => tab(false);
    button("live").onclick = () => tab(true);
    const dialog = document.querySelector("dialog");
    const content = el("content");
    function sheet(title, hint, confirm, action) {
        show("title", title);
        show("hint", hint);
        show("invalid", "");
        content.replaceChildren();
        show("close", action ? t("Batal", "Cancel") : t("Tutup", "Close"));
        button("confirm").hidden = !action;
        show("confirm", confirm);
        button("confirm").onclick = () => action?.();
        if (!dialog.open)
            dialog.showModal();
        dialog.scrollTop = 0;
    }
    button("close").onclick = () => dialog.close();
    dialog.onclick = e => { if (e.target === dialog)
        dialog.close(); };
    button("about").onclick = () => {
        sheet("KYRO 2.0 · Alpha 11", t("Xiaomi 13T (aristotle)\nSensor dibaca saat halaman terlihat. Data tetap di perangkat.", "Xiaomi 13T (aristotle)\nSensors are read while this page is visible. Data stays on your phone."), "");
        content.append(make("p", t("Referensi desain modul dan profil daya", "Module design and power profile credits")), make("p", t("KYRO · HyperTweaks\nUkriu · HyperUnlock\nNvdorman · HyperCharge\nfemmynuppu · kredit komunitas\n@femii2 · femii2_extended_13T\nJUANIMAN · PerfMTK\nTim KernelSU · WebUI dan akses modul", "KYRO · HyperTweaks\nUkriu · HyperUnlock\nNvdorman · HyperCharge\nfemmynuppu · community credit\n@femii2 · femii2_extended_13T\nJUANIMAN · PerfMTK\nKernelSU team · WebUI and module access")));
    };
    button("guardDetail").onclick = () => {
        sheet("RAM Guard", t("KYRO memantau tekanan memori. Aplikasi tetap berjalan dan cache tetap utuh.", "KYRO monitors memory pressure. It leaves apps and caches alone."), "");
        content.append(make("p", t("Tiap 6 detik, KYRO membaca perkiraan RAM yang masih bisa dipakai (MemAvailable). Jika angkanya 10% atau kurang dari total RAM, status di Monitor berubah menjadi “RAM menipis”.", "Every 6 seconds, KYRO reads the estimated available memory (MemAvailable). At 10% of total RAM or lower, Monitor shows “Low memory”.")), make("p", t("Jika angka itu tidak tersedia, KYRO memeriksa waktu tunggu akibat tekanan memori (PSI). Peringatan muncul saat rata-rata 10 detik mencapai 5%.", "If that reading is missing, KYRO checks memory stalls using PSI. A 10-second average of 5% or more triggers the warning.")), make("p", t("Sebaiknya biarkan mati. Pemeriksaan berkala bisa membuat beban CPU melonjak.", "We recommend leaving this off. Periodic checks can cause CPU spikes.")));
    };
    button("bbrDetail").onclick = () => {
        sheet("TCP BBR", "Bottleneck Bandwidth and Round-Trip Time", "");
        content.append(make("p", t("BBR memperkirakan kapasitas bagian paling lambat di jalur jaringan dan waktu tercepat paket pergi-pulang. Kernel memakai dua perkiraan ini untuk mengatur laju pengiriman data TCP.", "BBR estimates the bandwidth of the slowest link and the shortest round-trip time. The kernel uses both to pace outgoing TCP data.")), make("p", t("Saat aktif, KYRO memilih BBR untuk koneksi TCP baru. Saat dimatikan, KYRO mengembalikan pilihan sebelumnya. Jika sistem sudah memakai BBR sejak awal, BBR bisa tetap aktif.", "KYRO sets BBR as the default for new TCP connections. Switching it off restores the previous choice. If BBR was already the system default, it may stay active.")), make("p", t("Hasilnya bergantung pada jaringan. BBR tidak mengatur trafik UDP dan tidak menjamin ping lebih rendah.", "Results depend on your network. BBR does not control UDP traffic or guarantee lower ping.")));
    };
    const domainLabels = ["CPU 0–3", "CPU 4–6", "CPU 7", "Mali-G610"];
    const emptyLimits = "0,0,0,0";
    function hasCustom() { return !!draft.limits && draft.limits !== emptyLimits; }
    function powerOptions() {
        return Object.entries(names).filter(([id]) => id !== "custom" || hasCustom());
    }
    function waiting(title) {
        sheet(title, t("Membaca dari perangkat…", "Reading from device…"), "");
        const marker = make("div");
        content.append(marker);
        return () => dialog.open && marker.isConnected;
    }
    button("tune").onclick = async () => {
        const title = t("Batas CPU dan GPU", "CPU and GPU limits");
        const open = waiting(title);
        try {
            const tables = await request("clocks");
            if (!open())
                return;
            if (!Array.isArray(tables) || tables.length !== 4 || !tables.some(d => d?.steps?.length))
                throw Error();
            const limits = (draft.limits || emptyLimits).split(",");
            sheet(title, t("Pilih frekuensi maksimum untuk profil Kustom. HyperOS tetap bisa menurunkannya sesuai suhu dan daya.", "Set maximum frequencies for the Custom profile. HyperOS can lower them to manage heat and power."), t("Terapkan", "Apply"), () => {
                const values = fields.map(f => f.value);
                if (fields.some(f => f.selectedOptions[0]?.disabled))
                    return show("invalid", t("Ada batas lama yang tidak tersedia. Pilih Sistem atau frekuensi yang tersedia.", "A saved limit is unavailable. Choose System or an available frequency."));
                if (values.every(v => v === "0"))
                    return show("invalid", t("Pilih setidaknya satu batas. Untuk melepas semuanya, pilih profil Bawaan.", "Set at least one limit. To release all limits, choose the System profile."));
                draft.limits = values.join(",");
                draft.profile = "custom";
                dialog.close();
                applyProfile();
            });
            const fields = tables.map((d, i) => {
                const mhz = (v) => unit(v / (i === 3 ? 1e6 : 1000), " MHz");
                const ceiling = d?.ceiling ?? d?.max ?? 0;
                const steps = (d?.steps || []).filter(v => Number.isSafeInteger(v) && v > 0 && v <= ceiling).sort((a, b) => b - a);
                const options = steps.map((v) => [String(v), mhz(v)]);
                const inherits = t("Sistem", "System");
                const field = select("", [["0", steps.length ? inherits : dash], ...options], steps.includes(+limits[i]) ? limits[i] : "0");
                field.id = "domain" + i;
                if (+limits[i] > 0 && !steps.includes(+limits[i])) {
                    const saved = new Option(mhz(+limits[i]) + t(" · tidak tersedia", " · unavailable"), limits[i]);
                    saved.disabled = true;
                    field.add(saved);
                    field.value = limits[i];
                    field.options[0].text = inherits;
                }
                else
                    field.disabled = !steps.length;
                const label = field.parentElement;
                label.className = "clock";
                const description = make("span", domainLabels[i]);
                description.append(make("small", d && steps.length ? t("Batas saat ini ", "Current cap ") + mhz(d.max) : t("Tidak tersedia", "Unavailable")));
                label.prepend(description);
                return field;
            });
            const note = make("p", t("Daftar mengikuti batas sistem saat ini. Perubahan juga berlaku untuk aplikasi yang memakai profil Kustom.", "Available frequencies follow current system limits. Changes apply to all apps using Custom."));
            note.className = "note";
            content.append(note);
        }
        catch {
            if (open())
                sheet(title, t("Tabel frekuensi belum terbaca. Coba lagi.", "Frequency tables unavailable. Try again."), "");
        }
    };
    const slotsTitle = () => t("Profil tersimpan", "Saved profiles");
    button("library").onclick = async () => {
        const open = waiting(slotsTitle());
        try {
            const items = await request("profiles");
            if (open())
                showSlots(items);
        }
        catch {
            if (open())
                sheet(slotsTitle(), t("Profil belum terbaca. Coba lagi.", "Could not load profiles. Try again."), "");
        }
    };
    function showSlots(items) {
        sheet(slotsTitle(), t("Ketuk profil untuk memuat setelan daya, layar, sentuhan, aturan aplikasi, RAM Guard, dan TCP BBR. ZRAM tetap sama.", "Tap a saved profile to load power, display, touch, app rules, RAM Guard and TCP BBR settings. ZRAM stays unchanged."), "");
        const format = new Intl.DateTimeFormat(english ? "en-GB" : "id-ID", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });
        const autos = items.filter(v => v.slot > 5).sort((a, b) => b.time - a.time);
        for (const slot of [1, 2, 3, 4, 5, ...autos.map(item => item.slot)]) {
            const auto = slot > 5;
            if (slot === autos[0]?.slot)
                content.append(make("h3", t("Cadangan otomatis", "Automatic backups")));
            const item = items.find(v => v.slot === slot);
            const row = make("div");
            row.className = "slot";
            const target = make("button", (auto ? "" : slot + " · ") + (item ? names[item.config.profile] : t("Kosong", "Empty")));
            target.disabled = !item;
            if (item) {
                const hz = item.config.hz === "stock" ? t("Otomatis", "Auto") : item.config.hz + " Hz";
                target.append(make("small", hz + " · " + format.format(item.time * 1000)));
                target.setAttribute("aria-label", t("Muat profil ", "Load profile ") + slot + " · " + names[item.config.profile] + " · " + hz);
                target.onclick = () => sheet(t("Muat profil ", "Load profile ") + slot + "?", names[item.config.profile] + " · " + hz + "\n" + t("Setelan saat ini bisa dikembalikan lewat Muat profil sebelumnya. ZRAM tetap sama.", "Use Load previous profile to undo this change. ZRAM stays unchanged."), t("Muat", "Load"), () => { dialog.close(); void mutate("restore", [String(slot), String(item.time)]); });
            }
            const save = make("button", item ? t("Ganti", "Replace") : t("Simpan", "Save"));
            save.setAttribute("aria-label", save.textContent + " · " + slot);
            const write = async () => {
                const open = waiting(slotsTitle());
                show("hint", t("Menyimpan profil…", "Saving profile…"));
                try {
                    const saved = await request("save", [String(slot)]);
                    if (open())
                        showSlots(saved);
                }
                catch {
                    if (open())
                        sheet(slotsTitle(), t("Profil gagal disimpan. Coba lagi.", "Could not save profile. Try again."), "");
                }
            };
            save.onclick = () => item ? sheet(t("Ganti profil ", "Replace profile ") + slot + "?", t("Salinan lama akan diganti dengan setelan saat ini.", "Your current settings will replace this saved copy."), t("Ganti", "Replace"), write) : void write();
            row.append(target);
            if (!auto)
                row.append(save);
            if (item) {
                const remove = make("button", t("Hapus", "Delete"));
                remove.className = "delete";
                remove.setAttribute("aria-label", remove.textContent + " · " + slot);
                remove.onclick = () => sheet(t("Hapus salinan ini?", "Delete this copy?"), names[item.config.profile] + " · " + format.format(item.time * 1000) + "\n" + t("Profil yang aktif tetap sama.", "Your active profile stays unchanged."), t("Hapus", "Delete"), async () => {
                    const open = waiting(slotsTitle());
                    try {
                        const next = await request("delete", [String(slot), String(item.time)]);
                        if (open())
                            showSlots(next);
                    }
                    catch {
                        if (open())
                            sheet(slotsTitle(), t("Salinan tidak terhapus. Muat ulang daftar.", "Copy not deleted. Reload the list."), "");
                    }
                });
                row.append(remove);
            }
            content.append(row);
        }
    }
    function picker(title, hint, items, current, commit) {
        let choice = current;
        sheet(title, hint, t("Terapkan", "Apply"), () => { commit(choice); dialog.close(); applyProfile(); });
        for (const [key, name, detail] of items) {
            const row = make("label");
            row.className = "option";
            const text = make("span", name);
            if (detail)
                text.append(make("small", detail));
            const radio = make("input");
            radio.type = "radio";
            radio.name = "choice";
            radio.value = key;
            radio.checked = key === current;
            radio.onchange = () => choice = key;
            row.append(text, radio);
            content.append(row);
        }
    }
    button("profile").onclick = () => picker(t("Profil daya", "Power profile"), t("Frekuensi mengikuti tabel yang disediakan driver.", "Frequencies follow the steps supported by the driver."), [
        ["stock", names.stock, t("Kembalikan batas awal sistem.", "Restore the original system limits.")],
        ["eco", names.eco, t("Batasi frekuensi puncak hingga 55%. Aplikasi bisa terasa lebih lambat.", "Cap peak frequency at 55%. Apps may feel slower.")],
        ["battery", names.battery, t("Batasi frekuensi puncak sekitar 70% untuk mengurangi beban.", "Cap peak frequency at about 70% to reduce power use.")],
        ["balanced", names.balanced, t("Gunakan batas sekitar 85% untuk aktivitas harian.", "Use a cap of about 85% for everyday use.")],
        ["performance", names.performance, t("Lepaskan batas KYRO hingga batas awal perangkat. Tanpa overclock.", "Remove KYRO limits up to the original maximum. No overclocking.")],
        ...(hasCustom() ? [["custom", names.custom, t("Gunakan batas CPU dan GPU yang kamu simpan.", "Use your saved CPU and GPU limits.")]] : [])
    ], draft.profile, key => draft.profile = key);
    button("rate").onclick = () => picker("Refresh rate", t("KYRO meminta batas bawah dan atas yang sama. HyperOS dapat menurunkan Hz untuk menjaga suhu dan daya.", "KYRO requests the same minimum and maximum rate. HyperOS may lower it to manage temperature and battery use."), [
        ["stock", t("Otomatis", "Automatic")], ...info.perf.hz.filter(n => [60, 90, 120, 144].includes(n)).map(n => [String(n), n + " Hz"])
    ], draft.hz, key => draft.hz = key);
    function select(title, entries, value) {
        const label = make("label", title), node = make("select");
        for (const [key, text] of entries)
            node.add(new Option(text, key));
        node.value = value;
        label.append(node);
        content.append(label);
        return node;
    }
    const off = () => t("Nonaktif", "Off");
    const yesNo = (value) => value === true ? t("Ya", "Yes") : value === false ? t("Tidak", "No") : dash;
    const heatLabel = (level) => level === 2 ? t("Sedang", "Moderate") : level === 3 ? t("Berat", "Severe") : off();
    function optionsDialog(id, hint, entries, key) {
        const options = info?.options;
        if (!options)
            return;
        const title = el(id).querySelector("span[data-en]").textContent;
        sheet(title, hint, t("Terapkan", "Apply"), () => {
            if (!entries.some(([k]) => k === field.value))
                return;
            const next = { ...options, [key]: field.value };
            if (key === "care")
                next.language = english ? "en" : "id";
            dialog.close();
            void mutate("options", [next.care, next.language, next.sleepProfile, "keep", next.singlePage].map(String));
        });
        const field = select(t("Pilihan", "Selection"), entries, String(options[key]));
        field.id = "optionValue";
    }
    button("care").onclick = () => {
        const levels = Array.from({ length: 16 }, (_, i) => [String(75 + i), (75 + i) + "%"]);
        optionsDialog("care", t("KYRO mengirim satu pengingat per sesi pengisian lewat notifikasi Shell Android. Kamu tetap perlu mencabut kabel. Pengisian tidak berhenti otomatis.", "KYRO posts one Android Shell notification per charge. Unplug the charger yourself. Charging does not stop automatically."), [["0", off()], ...levels], "care");
        const note = make("p", t("Driver 13T belum menunjukkan dukungan bypass baterai atau batas pengisian dalam persen. HyperOS tetap mengatur kecepatan pengisian.", "No verified hardware bypass or percentage cutoff is available on this 13T. HyperOS controls charging speed."));
        note.className = "note";
        content.append(note);
    };
    function heatChange(current, { key, value }) {
        const state = { ...current };
        if (key === "now")
            state.heat = value ? state.heatLevel : 0;
        if (key === "boot")
            state.bootHeat = value ? state.heatLevel : 0;
        if (key === "level") {
            state.heatLevel = value;
            if (state.heat)
                state.heat = value;
            if (state.bootHeat)
                state.bootHeat = value;
        }
        return state;
    }
    function validHeat(s) {
        return !!s && [2, 3].includes(s.heatLevel) && [0, s.heatLevel].includes(s.heat) &&
            [0, s.heatLevel].includes(s.bootHeat) && typeof s.canSeparate === "boolean";
    }
    button("adaptive").onclick = () => {
        if (!info?.options)
            return;
        sheet(t("Respons suhu KYRO", "KYRO heat response"), t("Atur kapan KYRO merespons panas. Proteksi suhu Android dan HyperOS tetap aktif.", "Choose when KYRO responds to heat. Android and HyperOS thermal protection stays on."), "");
        const wrapper = make("div");
        wrapper.className = "heatControls";
        content.append(wrapper);
        const pendingChanges = [];
        const toggle = (key, title, help) => {
            const label = make("label");
            label.className = "row";
            const text = make("span", title), detail = make("small", help);
            const control = make("input");
            control.id = key === "now" ? "heatNow" : "heatBoot";
            control.type = "checkbox";
            control.setAttribute("role", "switch");
            control.setAttribute("aria-label", title);
            detail.id = control.id + "Description";
            control.setAttribute("aria-describedby", detail.id);
            control.onchange = () => enqueue({ key, value: +control.checked });
            text.append(detail);
            label.append(text, control);
            wrapper.append(label);
            return control;
        };
        const now = toggle("now", t("Sesi ini", "This session"), t("Langsung berlaku sampai ponsel dimulai ulang.", "Takes effect immediately until the next restart."));
        const boot = toggle("boot", t("Setelah reboot", "After restart"), t("Berlaku mulai reboot berikutnya dan seterusnya.", "Applies at the next restart and on future boots."));
        const field = select(t("Ambang respons KYRO", "KYRO response threshold"), [["2", heatLabel(2)], ["3", heatLabel(3)]], String(info.options.heatLevel));
        field.id = "heatLevel";
        field.onchange = () => enqueue({ key: "level", value: Number(field.value) });
        const saved = make("p");
        saved.className = "heatSummary";
        saved.id = "heatSummary";
        saved.setAttribute("role", "status");
        const note = make("p", t("Saat ambang tercapai atau status suhu tidak tepercaya, KYRO memakai Hemat dan mengembalikan layar serta sentuhan ke sistem. Hemat+ dan Kustom tetap dipakai jika dipilih sebagai profil utama.", "At the threshold or if readings are unreliable, KYRO uses Battery saver and returns display and touch to Android. Battery saver+ and Custom main profiles stay in place."));
        note.className = "note";
        content.append(saved, note);
        function sync() {
            if (!wrapper.isConnected || !dialog.open)
                return;
            const base = info?.options;
            const ready = validHeat(base) && base.canSeparate && !!info && !info.blocked;
            now.disabled = boot.disabled = field.disabled = !ready;
            if (!validHeat(base) || !ready) {
                for (const item of [now, boot, field])
                    item.setAttribute("aria-busy", "false");
                put(saved, t("Setelan belum tersedia. Periksa koneksi KernelSU dan status modul.", "Settings unavailable. Check KernelSU and module status."));
                return;
            }
            const state = pendingChanges.reduce(heatChange, base);
            now.checked = !!state.heat;
            boot.checked = !!state.bootHeat;
            field.value = String(state.heatLevel);
            for (const [key, input] of [["now", now], ["boot", boot], ["level", field]])
                input.setAttribute("aria-busy", String(pendingChanges.some(v => v.key === key)));
            put(saved, pendingChanges.length ? t("Menyimpan…", "Saving…") :
                t("Sekarang · ", "Now · ") + heatLabel(state.heat) + t("\nSetelah reboot · ", "\nAfter restart · ") + heatLabel(state.bootHeat));
        }
        function enqueue(change) {
            if (!info?.options?.canSeparate || info.blocked)
                return;
            show("invalid", "");
            const tail = pendingChanges.length - 1;
            if (tail >= 1 && pendingChanges[tail].key === change.key)
                pendingChanges[tail] = change;
            else
                pendingChanges.push(change);
            sync();
            if (pendingChanges.length === 1)
                void flush();
        }
        async function flush() {
            changing = true;
            clearTimeout(timer);
            render();
            try {
                while (pendingChanges.length && info?.options && !info.blocked) {
                    const change = pendingChanges[0];
                    const result = await request("heat", [change.key, String(change.value)]);
                    const observed = change.key === "now" ? Number(!!result?.heat) : change.key === "boot" ? Number(!!result?.bootHeat) : result?.heatLevel;
                    if (!validHeat(result) || observed !== change.value)
                        throw Error(t("Pilihan belum terverifikasi.", "Could not verify your selection."));
                    const { heat, bootHeat, heatLevel, canSeparate } = result;
                    Object.assign(info.options, { heat, bootHeat, heatLevel, canSeparate });
                    pendingChanges.shift();
                    sync();
                }
            }
            catch (error) {
                pendingChanges.length = 0;
                const message = error instanceof Error ? error.message : t("Setelan gagal disimpan.", "Could not save settings.");
                try {
                    info = await request("status");
                    draft = { ...info.config };
                }
                catch {
                    info = undefined;
                }
                if (wrapper.isConnected && dialog.open)
                    show("invalid", message);
                else
                    toast(message);
            }
            finally {
                changing = false;
                sync();
                render();
                lastPanel = 0;
                schedule(0);
            }
        }
        sync();
    };
    button("sleepProfile").onclick = () => optionsDialog("sleepProfile", t("Profil ini hanya berlaku saat Hemat saat layar mati aktif. Layar yang menyala akan mengembalikan aturan sebelumnya.", "Used only when screen-off savings are enabled. Waking the screen restores your normal rules."), [["battery", names.battery], ["eco", names.eco]], "sleepProfile");
    button("pageMode").onclick = () => optionsDialog("pageMode", t("Jika semua swap memakai ZRAM, kamu bisa membatasi pembacaan ke satu halaman. Ini bisa mengurangi pembacaan yang sia-sia, tetapi akses berurutan bisa lebih lambat. Ukuran ZRAM tetap sama.", "When all swap is on ZRAM, reading a single page can reduce unnecessary reads but slow sequential access. ZRAM size stays the same."), [["0", t("Ikuti sistem", "System default")], ["1", t("Satu halaman", "One page")]], "singlePage");
    button("generate").onclick = async () => {
        const title = t("Buat profil otomatis", "Generate a profile");
        const open = waiting(title);
        try {
            const g = await request("generate");
            if (!open())
                return;
            const limits = g.customLimits.limits;
            if (!g.customLimits.compatible || !limits || g.cpu.length !== 3 || g.gpu.length !== 1)
                throw Error();
            const caps = [...g.cpu.map(v => v.ceilingKHz), g.gpu[0].ceilingHz];
            const presets = ["balanced", "battery", "eco"];
            if (!presets.every(k => /^[1-9]\d{0,8}(,[1-9]\d{0,8}){3}$/.test(limits[k]) && limits[k].split(",").every((v, i) => +v <= caps[i])))
                throw Error();
            sheet(title, t("KYRO menghitung batas dari tabel driver saat ini. Jika diterapkan, hasilnya mengganti profil Kustom, termasuk untuk aplikasi yang memakainya.", "KYRO uses the current driver tables. Applying these limits replaces Custom for all apps using that profile."), t("Terapkan", "Apply"), () => {
                const key = field.value;
                if (!presets.includes(key))
                    return;
                draft.limits = limits[key];
                draft.profile = "custom";
                dialog.close();
                applyProfile();
            });
            const field = select(t("Profil acuan", "Base profile"), presets.map(k => [k, names[k]]), "balanced");
            field.id = "preset";
            const readings = make("dl");
            readings.className = "readings estimates";
            const cells = [...g.cpu.map(v => v.cpus ? "CPU " + v.cpus.replace(/-/g, "–") : v.id), "Mali-G610"].map(name => {
                const row = make("div"), value = make("dd");
                row.append(make("dt", name), value);
                readings.append(row);
                return value;
            });
            const update = () => limits[field.value].split(",").forEach((v, i) => {
                const scale = i === 3 ? 1e6 : 1000;
                put(cells[i], unit(+v / scale, " MHz"));
            });
            field.onchange = update;
            update();
            content.append(readings);
            if (g.ram.zramGiB) {
                const note = make("p", t("RAM terdeteksi ", "Detected RAM ") + gib(g.ram.totalKiB) + t(". Saran ZRAM ", ". Suggested ZRAM ") + g.ram.zramGiB + t(" GiB. Setelan memori tidak ikut berubah.", " GiB. Memory settings stay unchanged."));
                note.className = "note";
                content.append(note);
            }
        }
        catch {
            if (open())
                sheet(title, t("Belum ada tabel frekuensi lengkap untuk ketiga kelompok CPU dan GPU.", "Complete frequency tables for all three CPU groups and the GPU are unavailable."), "");
        }
    };
    button("gameModes").onclick = async () => {
        const title = t("Mode game Android", "Android Game Mode");
        const open = waiting(title);
        try {
            const items = (await request("packages")).filter(id => validApps([id])).sort();
            if (!open())
                return;
            if (!items.length)
                throw Error();
            sheet(title, t("Pilih game untuk melihat mode yang didukung Android. Perubahan disimpan oleh Android dan tetap berlaku setelah profil KYRO direset.", "Select a game to see the modes Android supports. Android saves this choice separately, so it survives a KYRO reset."), "");
            const list = select(t("Aplikasi terpasang", "Installed apps"), [["", t("Pilih game", "Choose a game")], ...items.map((v) => [v, v])], "");
            list.id = "gamePackage";
            const details = make("div");
            details.id = "gameResult";
            content.append(details);
            list.onchange = async () => {
                const pkg = list.value;
                button("confirm").hidden = true;
                details.replaceChildren();
                show("invalid", "");
                if (!items.includes(pkg))
                    return;
                put(details, t("Memeriksa dukungan…", "Checking support…"));
                const current = () => details.isConnected && dialog.open && list.value === pkg;
                try {
                    const data = await request("modes", [pkg]);
                    if (!current())
                        return;
                    const labels = { standard: t("Standar", "Standard"), performance: names.performance, battery: names.battery, custom: names.custom };
                    const modes = data.available.split(",").filter(k => Object.hasOwnProperty.call(labels, k));
                    if (!modes.includes(data.current))
                        throw Error();
                    details.replaceChildren();
                    const field = select(t("Mode Android", "Android mode"), modes.map(k => [k, labels[k]]), data.current);
                    details.append(field.parentElement);
                    show("confirm", t("Terapkan", "Apply"));
                    const apply = button("confirm");
                    apply.hidden = false;
                    apply.onclick = async () => {
                        if (!current() || !modes.includes(field.value))
                            return;
                        const mode = field.value;
                        apply.hidden = true;
                        list.disabled = field.disabled = true;
                        try {
                            const after = await request("game", [pkg, mode]);
                            if (after.current !== mode)
                                throw Error();
                            if (current()) {
                                dialog.close();
                                toast(t("Mode Android aktif · ", "Android mode · ") + labels[mode]);
                            }
                        }
                        catch {
                            if (current())
                                show("invalid", t("Mode belum terverifikasi. Pilih ulang game untuk memeriksanya.", "Mode unverified. Select the game again to check."));
                        }
                        finally {
                            list.disabled = field.disabled = false;
                        }
                    };
                }
                catch {
                    if (current())
                        put(details, t("Android belum menyediakan mode untuk aplikasi ini.", "Android has no available modes for this app."));
                }
            };
        }
        catch {
            if (open())
                sheet(title, t("Daftar aplikasi belum terbaca.", "Installed apps unavailable."), "");
        }
    };
    function rules() {
        return draft.rules ? draft.rules.split(",").map(entry => entry.split(":")) : [];
    }
    function appProfiles() {
        const entries = rules();
        sheet(t("Profil per aplikasi", "App profiles"), t("KYRO memeriksa aplikasi aktif tiap 6 detik. Hemat saat layar mati dan respons suhu KYRO mendapat prioritas.", "KYRO checks the foreground app every 6 seconds. Screen-off savings and KYRO heat response take priority."), t("Tambah aplikasi", "Add app"), entries.length < 16 ? () => editRule(entries, -1) : undefined);
        if (!entries.length)
            content.append(make("p", t("Belum ada profil khusus. Semua aplikasi mengikuti profil utama.", "All apps currently use your main profile.")));
        entries.forEach(([pkg, profile, hz, touch], idx) => {
            const row = make("button");
            row.className = "rule";
            row.append(make("span", pkg), make("small", names[profile] + (hz === "inherit" ? "" : " · " + hz + " Hz") + ((touch === "game" || touch === "both") ? " · 480 Hz" : "") + ((touch === "render" || touch === "both") ? " · Render" : "")));
            row.onclick = () => editRule(entries, idx);
            content.append(row);
        });
    }
    button("perApp").onclick = appProfiles;
    function editRule(entries, idx) {
        const [pkg, mode, hz, touch] = entries[idx] ?? ["", draft.profile, "inherit"];
        const finish = () => {
            draft.rules = entries.map(row => row.join(":")).join(",");
            dialog.close();
            applyProfile();
        };
        sheet(t("Profil aplikasi", "App profile"), t("Pilih aplikasi dari ponsel atau ketik nama paketnya.", "Select an installed app or enter its package name."), t("Terapkan", "Apply"), () => {
            const id = field.value.trim();
            if (!validApps([id]) || entries.some(([k], i) => k === id && i !== idx)) {
                return show("invalid", t("Periksa nama paket. Setiap aplikasi hanya boleh punya satu profil.", "Enter a valid package name. Each app can have only one profile."));
            }
            const render = route.value === "render";
            const extra = report.value === "game" ? (render ? "both" : "game") : (render ? "render" : "");
            entries[idx < 0 ? entries.length : idx] = [id, power.value, rate.value, ...(extra ? [extra] : [])];
            finish();
        });
        const label = make("label", t("Nama paket", "Package name"));
        const field = make("input");
        field.type = "text";
        field.id = "packageName";
        field.autocapitalize = "off";
        field.spellcheck = false;
        field.maxLength = 150;
        field.placeholder = "com.example.game";
        field.value = pkg;
        label.append(field);
        const choose = make("button", t("Daftar aplikasi", "Installed apps"));
        choose.id = "loadApps";
        choose.className = "link";
        content.append(choose, label);
        choose.onclick = async () => {
            choose.disabled = true;
            show("invalid", "");
            try {
                const ids = (await request("packages")).filter(v => packageId.test(v)).sort();
                if (!choose.isConnected || !dialog.open)
                    return;
                if (!ids.length)
                    throw Error();
                const list = select(t("Aplikasi terpasang", "Installed apps"), [["", t("Pilih aplikasi", "Select an app")], ...ids.map((v) => [v, v])], "");
                list.id = "installed";
                list.onchange = () => { if (list.value)
                    field.value = list.value; };
                choose.replaceWith(list.parentElement);
            }
            catch {
                if (choose.isConnected) {
                    choose.disabled = false;
                    show("invalid", t("Daftar aplikasi belum terbaca. Ketik nama paket di bawah.", "App list unavailable. Enter the package name below."));
                }
            }
        };
        const power = select(t("Profil daya", "Power profile"), powerOptions(), mode);
        const rate = select("Refresh rate", [["inherit", t("Ikuti profil utama", "Use main profile")], ...info.perf.hz.map((n) => [String(n), n + " Hz"])], hz);
        if (!rate.value)
            rate.value = "inherit";
        const report = select(t("Laju sentuhan", "Touch rate"), [["inherit", t("Ikuti profil utama", "Use main profile")], ["game", "480 Hz · Goodix"]], touch === "game" || touch === "both" ? "game" : "inherit");
        report.id = "ruleTouch";
        if (!info.perf.touch)
            report.disabled = true;
        const route = select(t("Thread render", "Render threads"), [["system", t("Ikuti sistem", "System default")], ["render", t("CPU 4–7 · Uji coba", "CPU 4–7 · Experimental")]], touch === "render" || touch === "both" ? "render" : "system");
        route.id = "ruleRender";
        route.disabled = !info?.options?.route && route.value !== "render";
        if (!route.disabled) {
            const note = make("p", t("Khusus thread grafis game yang aktif. Bisa membuat ponsel lebih panas dan boros daya. Hz layar berbeda dari FPS game.", "Experimental. Only recognized graphics threads while the app is in front. May increase heat and power use. Display Hz does not guarantee game FPS."));
            note.className = "note";
            content.append(note);
        }
        if (idx >= 0) {
            const remove = make("button", t("Hapus profil aplikasi", "Remove app profile"));
            remove.id = "removeRule";
            remove.className = "link";
            remove.onclick = () => { entries.splice(idx, 1); finish(); };
            content.append(remove);
        }
    }
    button("undo").onclick = () => {
        const saved = info?.previous;
        if (!saved)
            return;
        sheet(t("Muat profil sebelumnya?", "Load previous profile?"), t("KYRO akan mengembalikan profil, layar, dan pengaturan otomatis sebelumnya. ZRAM tetap seperti sekarang.", "Restore the previous profile, display and automation settings. ZRAM stays unchanged."), t("Terapkan", "Apply"), () => {
            const { size, algo, managed } = info.config;
            draft = { ...saved, size, algo, managed };
            dialog.close();
            applyProfile();
        });
    };
    const sizes = ["4", "6", "8", "12", "24"];
    function memorySheet(size = String(draft.size), algo = draft.algo) {
        const m = info.mem;
        if (!m.algos.includes(algo))
            algo = "auto";
        sheet(t("Atur ZRAM", "Set up ZRAM"), t("KYRO hanya menyiapkan ZRAM jika tidak ada swap aktif. Setelan ini akan diperiksa lagi setiap boot.", "KYRO only sets up ZRAM when no swap is active. It checks this setting at each boot."), t("Terapkan ZRAM", "Apply ZRAM"), () => {
            if (!sizes.includes(cap.value) || !["auto", ...m.algos].includes(compression.value))
                return show("invalid", t("Pilih ukuran dan algoritma yang tersedia.", "Select a supported size and algorithm."));
            const apply = () => { dialog.close(); void mutate("memory", [cap.value, compression.value]); };
            if (+cap.value >= 12) {
                sheet(cap.value + t(" GiB untuk ZRAM?", " GiB for ZRAM?"), t("Sebaiknya mulai dari 8 GiB. Makin banyak data yang dikompresi, makin berat kerja CPU dan baterai bisa lebih cepat habis. ZRAM tidak menambah RAM fisik.", "We recommend starting with 8 GiB. Compressing more data can increase CPU load and battery use. ZRAM does not add physical RAM."), t("Lanjutkan", "Continue"), apply);
            }
            else
                apply();
        });
        const cap = select(t("Ukuran", "Size"), sizes.map(x => [x, x + " GiB" + (x === "8" ? t(" · disarankan", " · recommended") : "")]), size);
        const compression = select(t("Algoritma", "Algorithm"), [["auto", t("Otomatis · ", "Automatic · ") + (m.preferred || dash)], ...m.algos.map((a) => [a, a])], algo);
        content.append(make("p", m.little ? t("Saat menyiapkan ZRAM, KYRO meminta inti ", "Setup requests cores ") + m.little + t(". Kernel menentukan inti untuk kompresi.", ". The kernel selects the cores for compression.") : t("Kernel menentukan inti untuk kompresi.", "The kernel selects the cores for compression.")));
    }
    button("memory").onclick = () => memorySheet();
    button("reset").onclick = () => sheet(t("Pulihkan setelan awal?", "Restore defaults?"), t("Batalkan setelan KYRO dan kembalikan nilai yang tercatat sebelum perubahan. Swap aktif tetap berjalan sampai reboot.", "Restore the settings KYRO recorded before making changes. Active swap stays in use until restart."), t("Pulihkan", "Restore"), () => {
        dialog.close();
        void mutate("reset");
    });
    const flags = ["touch", "guard", "bbr", "sleep"];
    const switches = [];
    function updateDraft({ key, value }) {
        draft[key] = value;
    }
    for (const key of flags)
        input(key).onchange = () => {
            const change = { key, value: Number(input(key).checked) };
            updateDraft(change);
            const last = switches[switches.length - 1];
            if (switches.length > 1 && last.key === key)
                switches[switches.length - 1] = change;
            else
                switches.push(change);
            render();
            if (switches.length === 1)
                void flushSwitches();
        };
    async function flushSwitches() {
        clearTimeout(timer);
        while (switches.length && info && !info.blocked) {
            const { key, value } = switches[0];
            try {
                const result = await request("toggle", [key, String(value)]);
                if (!result?.config || result.config[key] !== value)
                    throw Error(t("Setelan belum tersimpan.", "Settings not saved."));
                info.config = result.config;
                info.previous = result.previous;
                info.mem.tcp = result.tcp;
            }
            catch (error) {
                toast(error instanceof Error ? error.message : t("Setelan gagal disimpan.", "Could not save settings."));
                try {
                    info = await request("status");
                }
                catch {
                    info = undefined;
                }
            }
            switches.shift();
            if (info) {
                draft = { ...info.config };
                for (const change of switches)
                    updateDraft(change);
            }
            render();
        }
        if (switches.length) {
            switches.length = 0;
            if (info)
                draft = { ...info.config };
            render();
        }
        schedule(0);
    }
    function tcpLabel(m) {
        show("tcpHelp", (m.bbr ? t("TCP aktif · ", "Active TCP · ") : t("BBR tidak tersedia · ", "BBR unavailable · ")) + (m.tcp?.toUpperCase() || dash));
    }
    function render() {
        const unavailable = !info || info.blocked || changing;
        const lock = unavailable || switches.length > 0;
        const perf = info?.perf, m = info?.mem;
        const adjustable = !!(perf?.cpu || perf?.gpu);
        el("settings").setAttribute("aria-busy", String(changing || switches.length > 0));
        const available = { sleep: adjustable, touch: perf?.touch, guard: perf?.guard, bbr: m?.bbr };
        for (const key of flags) {
            input(key).disabled = unavailable || !available[key];
            input(key).setAttribute("aria-busy", String(switches.some(s => s.key === key)));
            input(key).checked = !!available[key] && !!draft?.[key];
        }
        button("profile").disabled = lock || !adjustable;
        button("rate").disabled = lock || !perf?.hz.length;
        button("perApp").disabled = lock || !adjustable;
        button("tune").disabled = lock || !adjustable;
        button("library").disabled = lock;
        for (const key of ["care", "adaptive", "sleepProfile", "pageMode", "gameModes", "generate"])
            button(key).disabled = lock || !info?.options;
        button("pageMode").disabled = lock || !(info?.options?.zramOnly || info?.options?.singlePage);
        button("undo").hidden = !info?.previous;
        button("undo").disabled = lock;
        button("memory").disabled = lock || !m?.algos.length;
        button("reset").disabled = lock;
        rateStatus();
        if (!info || !perf || !m)
            return;
        const label = (id, text) => put(el(id).querySelector("b"), text);
        label("profile", names[draft.profile]);
        const o = info.options;
        if (o) {
            label("care", o.care ? o.care + "%" : off());
            label("adaptive", heatLabel(o.heat));
            show("heatHelp", validHeat(o) ? t("Setelah reboot · ", "After restart · ") + heatLabel(o.bootHeat) : dash);
            label("sleepProfile", names[o.sleepProfile]);
            label("pageMode", !o.zramOnly && !o.singlePage ? dash : o.singlePage && o.pageCluster === 0 ? t("1 halaman", "1 page") : o.singlePage ? t("Cek ulang", "Check") : t("Sistem", "System"));
        }
        label("tune", draft.profile === "custom" ? t("Aktif", "Active") : hasCustom() ? t("Edit", "Edit") : t("Atur", "Set up"));
        label("rate", draft.hz === "stock" ? t("Otomatis", "Automatic") : draft.hz + " Hz");
        const count = (n) => n + t(" aplikasi", n === 1 ? " app" : " apps");
        label("perApp", draft.rules ? count(rules().length) : t("Atur", "Set up"));
        label("memory", draft.managed ? draft.size + " GiB" : t("Atur", "Set up"));
        show("profileHelp", perf.cpu && perf.gpu ? t("CPU dan GPU", "CPU and GPU") : perf.cpu ? t("CPU · GPU mengikuti sistem", "CPU · System controls GPU") : perf.gpu ? t("GPU · CPU mengikuti sistem", "GPU · System controls CPU") : t("Kontrol frekuensi tidak tersedia", "Frequency control unavailable"));
        show("touchHelp", perf.touch ? t("Pertahankan mode 480 Hz di driver Goodix.", "Keep the Goodix driver in 480 Hz mode.") : t("Driver belum mendukung pengaturan ini.", "This driver does not support this control."));
        if (!m.algos.length)
            label("memory", t("Tidak tersedia", "Unavailable"));
        show("memHelp", !m.algos.length ? t("Perangkat ZRAM tidak terdeteksi", "No ZRAM device detected") : draft.managed ? t("Target · ", "Target · ") + (draft.algo === "auto" ? m.preferred : draft.algo) : t("Disarankan 8 GiB · ", "Suggested size 8 GiB · ") + (m.preferred || dash));
        tcpLabel(m);
        const warnings = [];
        if (info.thermalDisabled)
            warnings.push(t("Semua zona suhu yang terbaca nonaktif. Periksa proteksi suhu sebelum menjalankan aplikasi berat.", "All readable thermal zones are disabled. Check thermal protection before running demanding apps."));
        else if (info.conflicts.includes("thermal_engine_disabler_only"))
            warnings.push(t("Ada modul yang mematikan proteksi suhu. Periksa sebelum menjalankan aplikasi berat.", "A module disables thermal protection. Check it before running demanding apps."));
        if (info.blocked)
            warnings.push(info.conflicts ? t("Hanya Monitor yang tersedia. Nonaktifkan modul berikut di KernelSU lalu mulai ulang ponsel. ", "Monitoring only. Disable these modules in KernelSU and restart your phone. ") + info.conflicts.split(",").join(", ") : t("Hanya Monitor yang tersedia. Periksa status modul di KernelSU lalu mulai ulang ponsel.", "Monitoring only. Check the module in KernelSU and restart your phone."));
        if (info.problem)
            warnings.push(t("Sebagian perubahan belum terverifikasi. Periksa Monitor sebelum mencoba lagi.", "Some changes are unverified. Check Monitor before trying again."));
        show("conflict", warnings.join(" "));
        el("conflict").hidden = !warnings.length;
    }
    function applyProfile() {
        const d = draft;
        if (!Object.hasOwnProperty.call(names, d.profile) || !["stock", "60", "90", "120", "144"].includes(d.hz))
            return toast(t("Periksa pilihan profil.", "Check your profile settings."));
        void mutate("apply", [d.profile, d.hz, d.touch, d.guard, 0, 0, d.bbr, "-", d.rules || "-", d.sleep, ...(d.limits && d.limits !== emptyLimits ? [d.limits] : [])].map(String));
    }
    const numeric = (v) => typeof v === "number" && Number.isFinite(v);
    const unit = (v, suffix, n = 0) => numeric(v) ? v.toFixed(n).replace(".", t(",", ".")) + suffix : dash;
    const gib = (k) => numeric(k) ? unit(k / 1048576, " GiB", 2) : dash;
    const freq = (k) => numeric(k) ? unit(k / 1000, " MHz") : dash;
    const ratio = (a, b) => numeric(a) && numeric(b) && b > 0 && a >= 0 && a <= b ? gib(a) + " / " + gib(b) : dash;
    function used(s) {
        return numeric(s.ramTotal) && numeric(s.ramAvail) && s.ramTotal > 0 && s.ramAvail >= 0 && s.ramTotal >= s.ramAvail ? s.ramTotal - s.ramAvail : null;
    }
    function load(core, old) {
        if (!old)
            return null;
        const [idle, total] = core, [oldIdle, oldTotal] = old;
        if (!numeric(total) || !numeric(idle) || !numeric(oldTotal) || !numeric(oldIdle))
            return null;
        const dt = total - oldTotal, di = idle - oldIdle;
        return dt > 0 && di >= 0 && di <= dt ? Math.round(100 * (dt - di) / dt) : null;
    }
    let loads = [];
    let previous;
    let panelHz = null;
    let readback = false;
    let lastPanel = 0;
    let severity = null;
    let panel;
    function drawThermal() {
        const thermalNames = ["Normal", t("Ringan", "Light"), heatLabel(2), heatLabel(3), t("Kritis", "Critical"), t("Darurat", "Emergency"), t("Mati otomatis", "Shutdown")];
        const describe = (v) => numeric(v) && Number.isInteger(v) && thermalNames[v] ? thermalNames[v] + " · " + v : dash;
        show("severity", describe(severity));
        show("skinSeverity", describe(panel?.skinSeverity));
        show("skinC", unit(panel?.skinC ?? null, " °C", 1));
        show("overrideStatus", yesNo(panel?.statusOverride));
        show("halReady", panel?.halReady === true ? t("Siap", "Ready") : panel?.halReady === false ? t("Belum siap", "Not ready") : dash);
        const enabled = panel?.zonesEnabled, known = panel?.zonesKnown;
        show("zoneCount", numeric(enabled) && numeric(known) && enabled >= 0 && enabled <= known && known > 0 ? enabled + " / " + known : dash);
        show("dmHz", unit(panel?.displayManagerHz ?? null, " Hz"));
        show("sfHz", unit(panel?.surfaceHz ?? null, " Hz"));
        show("miuiLimit", unit(miuiHz, " Hz"));
        const main = info?.config.hz;
        show("primaryHz", !main ? dash : main === "stock" ? t("Otomatis", "Automatic") : unit(+main, " Hz"));
        let note = "";
        if (panel?.statusOverride === true) {
            note = t("Status suhu Android sedang dipaksa. Periksa pembacaan HAL sebelum menilai suhu perangkat.", "Android thermal status is overridden. Check the HAL readings before assessing device temperature.");
        }
        else if (!numeric(severity) || panel?.halReady !== true || !numeric(panel?.skinSeverity)) {
            note = t("Sebagian data suhu belum terbaca. Periksa lagi saat sensor tersedia.", "Some thermal readings are missing. Check again when sensors are available.");
        }
        else if (panel.skinSeverity !== severity) {
            note = t("Status Android dan sensor permukaan berbeda. Keduanya bisa mencakup sensor dan waktu pembacaan yang berbeda.", "Android and skin status differ. They can reflect different sensors and sampling times.");
        }
        el("thermalNote").hidden = !note;
        show("thermalNote", note);
    }
    let thermalHz = null, miuiHz = null;
    function rateStatus() {
        const hz = panelHz ?? previous?.data.hz ?? null;
        const profileTarget = previous?.mode && previous.mode !== "unknown" ? previous.targetHz : info?.config.hz;
        const target = profileTarget && profileTarget !== "stock" ? Number(profileTarget) : null;
        const mainTarget = info?.config.hz;
        const active = unit(hz, " Hz"), desired = unit(target, " Hz");
        show("requested", numeric(target) ? desired : t("Otomatis", "Automatic"));
        show("thermalHz", unit(thermalHz, " Hz"));
        const edited = draft && mainTarget !== draft.hz;
        show("rateHelp", edited ? t("Menerapkan…", "Applying…") : t("Layar saat ini · ", "Current display · ") + active);
        let notice = "";
        if (numeric(thermalHz) && target && thermalHz < target && !info?.blocked) {
            const cap = unit(thermalHz, " Hz");
            notice = t("HyperOS membatasi layar ke " + cap + " karena suhu. Target " + desired + ".", "HyperOS limits the display to " + cap + " due to heat. Target " + desired + ".");
        }
        else if (target && numeric(hz) && Math.abs(hz - target) > 0.5) {
            notice = t("Target " + desired + ". Layar masih berjalan di " + active + ".", "Target " + desired + ". The display is still running at " + active + ".");
            if (numeric(miuiHz) && miuiHz < target)
                notice += t(" Batas HyperOS saat ini ", " The current HyperOS limit is ") + unit(miuiHz, " Hz") + ".";
        }
        if (readback && numeric(hz) && !changing) {
            readback = false;
            toast(notice || (target && Math.abs(hz - target) < 0.5 ? t("Layar aktif di ", "Display running at ") + active : t("Layar saat ini · ", "Current display · ") + active));
        }
        show("rateNotice", notice);
        el("rateNotice").hidden = !notice;
        const actual = previous?.mode === "custom" ? previous.caps : null;
        const limits = info?.config.limits?.split(",").map(Number);
        const diff = [];
        if (actual && limits && !changing && !info?.blocked) {
            actual.forEach((v, i) => {
                if (!limits[i] || v === limits[i])
                    return;
                const factor = i === 3 ? 1e6 : 1000;
                const target = unit(limits[i] / factor, " MHz");
                const current = numeric(v) ? unit(v / factor, " MHz") : dash;
                diff.push(domainLabels[i] + t(" saat ini ", " now ") + current + t(", target ", ", target ") + target + ".");
            });
        }
        el("capNotice").hidden = !diff.length;
        show("capNotice", diff.join(" "));
    }
    function drawMonitor(sample, percentages) {
        const s = sample.data;
        show("gpu", unit(s.gpu, "%"));
        show("gpuKHz", freq(s.gpuKHz));
        show("touchHz", unit(s.touchHz, " Hz"));
        show("brightness", unit(s.brightness, "%"));
        show("display", unit(panelHz ?? s.hz, " Hz"));
        show("ramDetail", ratio(used(s), s.ramTotal));
        show("zram", s.zramTotal === 0 ? t("Tidak aktif", "Inactive") : ratio(s.zramUsed, s.zramTotal));
        show("phys", numeric(s.zramPhys) ? (s.zramPhys < 1024 ? unit(s.zramPhys, " KiB") : unit(s.zramPhys / 1024, " MiB", 1)) : dash);
        show("compression", s.zramAlgo || dash);
        show("pressure", info?.config.guard ? sample.pressure === "low" ? t("RAM menipis", "Low memory") : sample.pressure === "normal" ? "Normal" : dash : t("Nonaktif", "Off"));
        show("cpuTemp", unit(s.cpuTemp, " °C", 1));
        show("gpuTemp", unit(s.gpuTemp, " °C", 1));
        show("charging", s.charging === true ? t("Mengisi", "Charging") : s.charging === false ? (s.capacity === 100 ? t("Penuh", "Full") : t("Tidak mengisi", "Not charging")) : dash);
        show("capacity", unit(s.capacity, "%"));
        show("chargeType", s.chargeType?.replace(/_/g, " ") || dash);
        show("fastCharge", yesNo(s.fastCharge));
        show("suspended", yesNo(s.inputSuspended));
        show("endThreshold", unit(s.chargeControlEndThreshold, "%"));
        show("psiSome", unit(s.psiSomeAvg10, "%", 2));
        show("psiFull", unit(s.psiFullAvg10, "%", 2));
        show("powerHal", info?.options?.powerAidl ? t("Terdeteksi", "Detected") : dash);
        drawThermal();
        show("routing", sample.routing === "active" ? "CPU 4–7" : sample.routing === "waiting" ? t("Menunggu thread", "Waiting for thread") : sample.routing === "unavailable" ? dash : off());
        show("alertStatus", !info?.options?.care ? off() : sample.alert === "failed" ? t("Gagal dikirim", "Failed to send") : sample.alert === "sent" ? t("Terkirim", "Posted") : info.options.care + "%");
        show("volts", numeric(s.microvolts) ? unit(s.microvolts / 1e6, " V", 2) : dash);
        show("current", numeric(s.microamps) ? unit(s.microamps / 1000, " mA") : dash);
        show("cycles", unit(s.cycles, ""));
        show("soh", unit(s.soh, "%"));
        show("full", numeric(s.fullUAh) ? unit(s.fullUAh / 1000, " mAh") : dash);
        show("design", numeric(s.designUAh) ? unit(s.designUAh / 1000, " mAh") : dash);
        show("watts", numeric(s.microamps) && numeric(s.microvolts) ? unit(Math.abs(s.microamps * s.microvolts) / 1e12, " W", 2) : dash);
        const trigger = { cooldown: t("Pemulihan menunggu suhu turun", "Waiting for cooldown"), thermalUnknown: t("Status suhu tidak tepercaya", "Unreliable thermal status"), thermal: t("Status suhu", "Thermal status"), sleep: t("Layar mati", "Screen off"), rule: t("Profil aplikasi", "App profile"), none: t("Profil utama", "Main profile") };
        const mode = Object.prototype.hasOwnProperty.call(names, sample.mode) ? sample.mode : info?.config.profile;
        show("active", mode && !info?.blocked && !info?.problem ? names[mode] : dash);
        show("reason", info?.blocked ? dash : trigger[sample.reason] ?? (info?.config.rules || info?.config.sleep ? dash : trigger.none));
        const cores = el("cores");
        if (!s.cpu.length)
            put(cores, t("Data CPU belum tersedia.", "CPU data unavailable."));
        else if (cores.children.length !== s.cpu.length) {
            cores.replaceChildren(...s.cpu.map((_, i) => {
                const row = make("div"), bar = make("progress");
                bar.max = 100;
                row.append(make("span", "CPU " + i), bar, make("span"), make("span"));
                return row;
            }));
        }
        s.cpu.forEach((core, i) => {
            const [, bar, loadLabel, freqLabel] = cores.children[i].children;
            const value = percentages[i];
            bar.setAttribute("aria-label", t("Beban CPU ", "CPU usage ") + i);
            bar.setAttribute("value", String(value ?? 0));
            bar.setAttribute("aria-valuetext", unit(value, "%"));
            put(loadLabel, unit(value, "%"));
            put(freqLabel, freq(core[2]));
        });
        const zones = el("zones");
        if (!zones.closest("details").open)
            return;
        if (!s.temps.length) {
            put(zones, t("Tidak ada sensor yang terbaca.", "No sensors available."));
            return;
        }
        if (zones.children.length !== s.temps.length) {
            zones.replaceChildren(...s.temps.map(() => { const row = make("div"); row.append(make("dt"), make("dd")); return row; }));
        }
        s.temps.forEach(([name, value], i) => {
            const [label, temp] = zones.children[i].children;
            put(label, name);
            put(temp, unit(value, " °C", 1));
        });
    }
    document.querySelector("details").ontoggle = () => {
        if (previous)
            drawMonitor(previous, loads);
        if (document.querySelector("details").open && !pending)
            schedule(0);
    };
    const clock = new Intl.DateTimeFormat("id-ID", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
    function draw(sample, readDisplay) {
        const s = sample.data;
        if (s && s.cpu === null)
            s.cpu = [];
        if (!numeric(s?.time) || !Array.isArray(s.cpu) || !Array.isArray(s.temps) || Math.abs(Date.now() - s.time) > 10000)
            throw Error(t("Sampel kedaluwarsa.", "Sample out of date."));
        if (readDisplay) {
            panel = sample;
            severity = sample.severity;
            panelHz = sample.displayHz;
            thermalHz = sample.thermalHz;
            miuiHz = sample.miuiHz;
            lastPanel = Date.now();
        }
        loads = s.cpu.map((core, i) => load(core, previous?.data.cpu[i]));
        previous = sample;
        if (info && sample.tcp !== undefined && !changing && !switches.some(s => s.key === "bbr")) {
            info.mem.tcp = sample.tcp;
            tcpLabel(info.mem);
        }
        rateStatus();
        summary(s);
        if (!el("monitor").hidden)
            drawMonitor(sample, loads);
        else if (readDisplay)
            drawThermal();
    }
    const temperatureStops = [
        [0, [30, 90, 194], [129, 187, 255]],
        [20, [0, 109, 123], [73, 213, 225]],
        [30, [0, 117, 76], [78, 215, 149]],
        [36, [145, 94, 0], [240, 198, 86]],
        [43, [184, 65, 5], [255, 152, 76]],
        [52, [198, 31, 28], [255, 113, 94]],
        [65, [163, 16, 41], [255, 97, 109]],
        [80, [121, 11, 37], [255, 87, 130]]
    ];
    function batteryTemperature(value) {
        const node = el("batteryTemp");
        show("temp", unit(value, " °C", 1));
        if (!numeric(value)) {
            node.style.removeProperty("--temp-light");
            node.style.removeProperty("--temp-dark");
            return;
        }
        const c = Math.max(0, Math.min(80, value));
        const i = Math.max(1, temperatureStops.findIndex(([stop]) => stop >= c));
        const lo = temperatureStops[i - 1], hi = temperatureStops[i];
        const f = (c - lo[0]) / (hi[0] - lo[0]);
        const color = (theme) => "rgb(" + lo[theme].map((n, j) => Math.round(n + (hi[theme][j] - n) * f)).join(",") + ")";
        node.style.setProperty("--temp-light", color(1));
        node.style.setProperty("--temp-dark", color(2));
    }
    function summary(s) {
        const value = used(s);
        const target = info?.options?.care;
        const reminder = !!target && numeric(s.capacity) && s.capacity >= target && (s.charging === true || s.capacity === 100 && previous?.alert === "sent");
        el("careNotice").hidden = !reminder;
        if (reminder)
            show("careNotice", t("Baterai sudah " + s.capacity + "%. Kamu bisa mencabut pengisi daya sekarang.", "Battery at " + s.capacity + "%. You can unplug now."));
        show("sampleTime", t("Diperbarui ", "Updated ") + clock.format(s.time));
        batteryTemperature(s.temp);
        show("hz", unit(panelHz ?? s.hz, " Hz"));
        const pair = (id, amount, total) => {
            const display = ratio(amount, total);
            if (el(id).textContent === display)
                return;
            if (display === dash) {
                show(id, dash);
                return;
            }
            const [left, right] = display.split(" GiB / ");
            const hidden = make("span", " GiB");
            hidden.className = "sr";
            el(id).replaceChildren(left, hidden, " / " + right);
        };
        pair("ram", value, s.ramTotal);
        if (s.zramTotal === 0)
            show("zramTop", t("Tidak aktif", "Inactive"));
        else
            pair("zramTop", s.zramUsed, s.zramTotal);
        show("topTouch", unit(s.touchHz, " Hz"));
        for (const [id, amount, total] of [["ramBar", value, s.ramTotal], ["zramBar", s.zramUsed, s.zramTotal]]) {
            const value = numeric(amount) && numeric(total) && total > 0 && amount >= 0 && amount <= total ? 100 * amount / total : null;
            show(id === "ramBar" ? "ramPercent" : "zramPercent", unit(value, "%"));
            const arc = el(id);
            arc.setAttribute("stroke-dashoffset", String(100 - (value ?? 0)));
            arc.setAttribute("visibility", value ? "visible" : "hidden");
        }
        el("intro").hidden = true;
        show("headline", t("Memori", "Memory"));
        show("summary", s.zramAlgo ? "ZRAM · " + s.zramAlgo.toUpperCase() : "");
        el("summary").hidden = !s.zramAlgo || !s.zramTotal;
        el("memoryTop").hidden = false;
    }
    function unavailable(error) {
        previous = undefined;
        panel = undefined;
        lastPanel = 0;
        panelHz = thermalHz = miuiHz = severity = null;
        rateStatus();
        el("thermalNote").hidden = true;
        el("careNotice").hidden = true;
        el("intro").hidden = false;
        batteryTemperature(null);
        el("memoryTop").hidden = true;
        el("summary").hidden = false;
        el("zones").replaceChildren();
        show("tcpHelp", t("Status TCP belum tersedia", "TCP status unavailable"));
        show("headline", host.ksu ? t("Data belum tersedia", "Data unavailable") : t("Buka dari KernelSU", "Open in KernelSU"));
        show("summary", host.ksu ? (error instanceof Error ? error.message : t("Tidak ada data. Coba lagi.", "No data. Try again.")) : t("Monitor dan pengaturan memerlukan jembatan KernelSU di Xiaomi 13T.", "Monitoring and settings need the KernelSU bridge on a Xiaomi 13T."));
        show("sampleTime", t("Belum terhubung", "Disconnected"));
        el("retry").hidden = !host.ksu;
        for (const node of document.querySelectorAll("main dd:not(.dial)"))
            put(node, dash);
        put(el("cores"), t("Menunggu sampel CPU.", "Waiting for CPU data."));
    }
    let timer = 0;
    let pending;
    function schedule(delay = 1000) {
        clearTimeout(timer);
        if (!document.hidden && !changing && !switches.length && host.ksu)
            timer = window.setTimeout(poll, delay);
    }
    async function poll() {
        clearTimeout(timer);
        if (pending || changing || switches.length || document.hidden)
            return;
        let delay = 1000;
        pending = (async () => {
            try {
                if (!info) {
                    info = await request("status");
                    draft = { ...info.config };
                    render();
                }
                if (document.hidden || changing)
                    return;
                const readDisplay = Date.now() - lastPanel >= 4000;
                const expanded = !el("monitor").hidden && document.querySelector("details").open;
                const sample = await request(readDisplay ? "panel" : "sample", expanded ? [] : ["brief"]);
                if (document.hidden)
                    return;
                draw(sample, readDisplay);
                el("retry").hidden = true;
            }
            catch (error) {
                unavailable(error);
                delay = 5000;
            }
        })();
        await pending;
        pending = undefined;
        schedule(delay);
    }
    async function mutate(op, args = []) {
        if (!info || info.blocked || changing)
            return;
        changing = true;
        clearTimeout(timer);
        render();
        try {
            await pending;
            const result = await request(op, args);
            if (!result?.config)
                throw Error(t("Status penerapan belum terbaca.", "Could not verify changes."));
            const changedRate = (op === "apply" || op === "restore") && result.config.hz !== info.config.hz;
            info = result;
            draft = { ...info.config };
            lastPanel = 0;
            if (changedRate) {
                previous = undefined;
                panel = undefined;
                panelHz = thermalHz = miuiHz = severity = null;
                readback = true;
            }
            toast(op === "reset" ? t("Setelan dipulihkan.", "Settings restored.") : op === "memory" ? t("Swap ZRAM sudah diverifikasi.", "ZRAM swap verified.") : changedRate ? t("Target tersimpan. Memeriksa layar…", "Target saved. Checking display…") : t("Setelan tersimpan.", "Settings saved."));
        }
        catch (error) {
            toast(error instanceof Error ? error.message : t("Perubahan belum terverifikasi.", "Changes not verified."));
            try {
                info = await request("status");
                draft = { ...info.config };
            }
            catch {
                info = undefined;
            }
        }
        finally {
            changing = false;
            render();
            schedule(0);
        }
    }
    button("retry").onclick = () => void poll();
    document.addEventListener("visibilitychange", () => {
        clearTimeout(timer);
        previous = undefined;
        panel = undefined;
        lastPanel = 0;
        panelHz = thermalHz = miuiHz = severity = null;
        rateStatus();
        batteryTemperature(null);
        if (!document.hidden) {
            el("intro").hidden = false;
            el("memoryTop").hidden = true;
            if (!changing && !switches.length && !dialog.open) {
                info = undefined;
                render();
            }
            void poll();
        }
    });
    const staticLabels = Array.from(document.querySelectorAll("[data-en]"), node => ({ node, id: node.textContent, en: node.dataset.en }));
    function language(en) {
        english = en;
        document.documentElement.lang = en ? "en" : "id";
        for (const { node, id, en } of staticLabels)
            put(node, t(id, en));
        for (const code of ["id", "en"])
            button(code).setAttribute("aria-pressed", String(code === document.documentElement.lang));
        names = en ? { stock: "System", battery: "Battery saver", balanced: "Balanced", performance: "Performance", eco: "Battery saver+", custom: "Custom" } : idNames;
        dark(document.documentElement.dataset.dark === "true");
        button("about").setAttribute("aria-label", t("Tentang KYRO", "About KYRO"));
        document.querySelector("nav").setAttribute("aria-label", t("Tampilan", "View"));
        document.querySelector(".hero").setAttribute("aria-label", t("Ringkasan", "Overview"));
        el("message").hidden = true;
        tab(!el("monitor").hidden);
        render();
        if (previous) {
            summary(previous.data);
            drawThermal();
        }
        else if (!host.ksu)
            unavailable(null);
        else if (el("retry").hidden) {
            show("headline", t("Membaca sensor", "Reading sensors"));
            show("summary", t("Menunggu data dari KernelSU.", "Waiting for KernelSU."));
            show("sampleTime", t("Menunggu data", "Waiting for data"));
        }
        else
            unavailable(null);
        if (!info) {
            show("profileHelp", t("CPU dan GPU", "CPU and GPU"));
            show("touchHelp", t("Menunggu informasi driver", "Waiting for driver info"));
            show("memHelp", t("Ukuran dan algoritma", "Size and algorithm"));
            show("tcpHelp", t("Menunggu informasi kernel", "Waiting for kernel info"));
        }
    }
    try {
        english = localStorage.getItem("kyroo.lang") === "en";
    }
    catch { }
    language(english);
    for (const code of ["id", "en"])
        button(code).onclick = () => {
            language(code === "en");
            try {
                localStorage.setItem("kyroo.lang", code);
            }
            catch { }
        };
    if (host.ksu)
        void poll();
})();

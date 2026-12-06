// Mon Claude — application Mac : une vraie fenêtre autour du dashboard.
//
// Au lancement : prépare Python (première fois seulement), démarre le serveur embarqué sur 127.0.0.1,
// puis l'affiche dans une fenêtre WebKit. Fermer la fenêtre garde le serveur (les réponses continuent,
// les notifications aussi) ; clic sur l'icône du Dock = la fenêtre revient. Quitter (⌘Q) arrête le serveur.
//
// Ce que WebKit ne fait pas tout seul, branché ici : menus et raccourcis (⌘C, ⌘V, ⌘A…), alert/confirm/prompt,
// sélecteur de fichiers (trombone), micro (dictée), téléchargements (export), liens externes (navigateur),
// notifications (pont JavaScript → centre de notifications de macOS).
import Cocoa
import CryptoKit
import UserNotifications
import WebKit

let env = ProcessInfo.processInfo.environment
let PORT = Int(env["MONCLAUDE_PORT"] ?? "") ?? 8780   // à part du service lancé par installer.sh (8765)
let AUTOTEST = env["MONCLAUDE_AUTOTEST"] == "1"         // essai automatique : ouvre, vérifie la page, imprime, quitte
let URL_DASH = URL(string: "http://127.0.0.1:\(PORT)/")!

func journal(_ s: String) { FileHandle.standardError.write(("[Mon Claude] " + s + "\n").data(using: .utf8)!) }

// ---------------------------------------------------------------- serveur
final class Serveur {
    let code: URL                     // code du dashboard embarqué dans l'app (lecture seule)
    let support: URL                  // Python isolé et journaux, hors de l'app
    var processus: Process?
    var chemin = ""                   // PATH pour trouver python3 et claude (une app ne lit pas le profil du terminal)

    init() {
        code = Bundle.main.resourceURL!.appendingPathComponent("dashboard")
        if let s = env["MONCLAUDE_SUPPORT"] { support = URL(fileURLWithPath: s) }
        else { support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("Mon Claude") }
    }

    var python: URL { support.appendingPathComponent("venv/bin/python") }
    var log: URL { support.appendingPathComponent("serveur.log") }

    @discardableResult
    func lancer(_ exe: String, _ args: [String], dossier: URL? = nil, sortie: URL? = nil, delai: TimeInterval = 600) throws -> (Int32, String) {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: exe)
        p.arguments = args
        if let d = dossier { p.currentDirectoryURL = d }
        var e = env; e["PATH"] = chemin; p.environment = e
        let tuyau = Pipe()
        if let s = sortie {
            if !FileManager.default.fileExists(atPath: s.path) { FileManager.default.createFile(atPath: s.path, contents: nil) }
            let h = try FileHandle(forWritingTo: s); h.seekToEndOfFile(); p.standardOutput = h; p.standardError = h
        } else { p.standardOutput = tuyau; p.standardError = tuyau }
        try p.run()
        let fin = Date().addingTimeInterval(delai)
        while p.isRunning && Date() < fin { Thread.sleep(forTimeInterval: 0.1) }
        if p.isRunning { p.terminate(); throw Erreur("« \(exe) » n'a pas fini à temps.") }
        let texte = sortie == nil ? String(data: tuyau.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? "" : ""
        return (p.terminationStatus, texte.trimmingCharacters(in: .whitespacesAndNewlines))
    }

    func trouverChemin() {
        if let impose = env["MONCLAUDE_PATH"], !impose.isEmpty { chemin = impose; return }  // installation atypique, ou essai hors ligne
        let maison = NSHomeDirectory()
        var dossiers = ["\(maison)/.local/bin", "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
        chemin = dossiers.joined(separator: ":")
        // le PATH de ton terminal (zsh), pour trouver claude là où il est installé
        if let (code, sortie) = try? lancer("/bin/zsh", ["-lc", "printf %s \"$PATH\""], delai: 8), code == 0, !sortie.isEmpty {
            dossiers = sortie.split(separator: ":").map(String.init) + dossiers
        }
        var vus = Set<String>()
        chemin = dossiers.filter { vus.insert($0).inserted }.joined(separator: ":")
    }

    func sante() -> Bool {
        var req = URLRequest(url: URL_DASH.appendingPathComponent("api/sante")); req.timeoutInterval = 1
        let sem = DispatchSemaphore(value: 0); var ok = false
        URLSession.shared.dataTask(with: req) { _, r, _ in ok = (r as? HTTPURLResponse)?.statusCode == 200; sem.signal() }.resume()
        _ = sem.wait(timeout: .now() + 2)
        return ok
    }

    /// Prépare Python si besoin, démarre le serveur, attend qu'il réponde. `etape` : message pour l'écran d'attente.
    func demarrer(etape: (String) -> Void) throws {
        try FileManager.default.createDirectory(at: support, withIntermediateDirectories: true)
        trouverChemin()
        if sante() { journal("un serveur répond déjà sur le port \(PORT) : utilisé tel quel"); return }
        // ponytail: un serveur restant d'une session précédente de l'app est réutilisé tel quel (même si l'app a été
        // mise à jour entre-temps). Plafond : il faut quitter l'app pour prendre la nouvelle version. Upgrade : /api/sante renvoie la version.
        let exigences = code.appendingPathComponent("requirements.txt")
        let empreinte = SHA256.hash(data: (try? Data(contentsOf: exigences)) ?? Data()).map { String(format: "%02x", $0) }.joined()
        let tampon = support.appendingPathComponent("requirements.sha256")
        let dejaPret = FileManager.default.isExecutableFile(atPath: python.path)
            && (try? String(contentsOf: tampon, encoding: .utf8)) == empreinte
        if !dejaPret {
            etape("Première ouverture : préparation de Python (1 à 2 minutes, connexion Internet nécessaire)…")
            if !FileManager.default.isExecutableFile(atPath: python.path) {
                let (c, py) = try lancer("/bin/bash", [code.appendingPathComponent("verifier.sh").path, "--python"], delai: 30)
                guard c == 0, !py.isEmpty else {
                    throw Erreur("Python 3.10 ou plus est introuvable. Installe-le (Homebrew : brew install python@3.12), puis rouvre Mon Claude.")
                }
                let (cv, _) = try lancer(py, ["-m", "venv", support.appendingPathComponent("venv").path], sortie: log)
                guard cv == 0 else { throw Erreur("Impossible de créer l'environnement Python. Journal : \(log.path)") }
            }
            etape("Installation des bibliothèques Python…")
            let (cp, _) = try lancer(python.path, ["-m", "pip", "install", "-q", "-r", exigences.path], sortie: log)
            guard cp == 0 else { throw Erreur("L'installation des bibliothèques a échoué (connexion Internet ?). Journal : \(log.path)") }
            try empreinte.write(to: tampon, atomically: true, encoding: .utf8)
        }
        etape("Démarrage…")
        let p = Process()
        p.executableURL = python
        p.arguments = ["-m", "app.serveur"]
        p.currentDirectoryURL = code
        var e = env
        e["PATH"] = chemin
        e["DASHBOARD_PORT"] = String(PORT)
        e["PYTHONDONTWRITEBYTECODE"] = "1"   // ne rien écrire dans l'app (sa signature resterait valide)
        p.environment = e
        if !FileManager.default.fileExists(atPath: log.path) { FileManager.default.createFile(atPath: log.path, contents: nil) }
        let h = try FileHandle(forWritingTo: log); h.seekToEndOfFile()
        p.standardOutput = h; p.standardError = h
        try p.run()
        processus = p
        for _ in 0..<100 {
            if sante() { return }
            if !p.isRunning { break }
            Thread.sleep(forTimeInterval: 0.3)
        }
        throw Erreur("Le serveur n'a pas démarré. Journal : \(log.path)")
    }

    func arreter() {
        guard let p = processus, p.isRunning else { return }
        p.terminate()
        for _ in 0..<30 where p.isRunning { Thread.sleep(forTimeInterval: 0.1) }
        if p.isRunning { kill(p.processIdentifier, SIGKILL) }
    }
}

// Bande du haut (sous les boutons rouge/orange/vert) : la page y laisse un vide ; cette poignée invisible
// déplace la fenêtre et l'agrandit au double-clic, comme une barre de titre normale.
final class Poignee: NSView {
    override var mouseDownCanMoveWindow: Bool { true }
    override func mouseDown(with e: NSEvent) {
        if e.clickCount == 2 { window?.performZoom(nil) } else { window?.performDrag(with: e) }
    }
}

struct Erreur: Error, CustomStringConvertible { let description: String; init(_ s: String) { description = s } }

// ---------------------------------------------------------------- pont des notifications
// La page utilise l'API Notification du navigateur ; WebKit dans une app ne l'a pas : on la remplace par un pont.
func scriptNotifications(permission: String) -> String {
    return """
    (() => {
      const pont = window.webkit.messageHandlers.monclaude;
      const ouvertes = new Map();
      class Notification {
        constructor(titre, opts = {}) {
          this.title = titre; this.tag = opts.tag || String(Math.random()); this.onclick = null;
          ouvertes.set(this.tag, this);
          pont.postMessage({ type: "notif", titre: String(titre), corps: String(opts.body || ""), tag: this.tag });
        }
        close() { ouvertes.delete(this.tag); pont.postMessage({ type: "fermer", tag: this.tag }); }
      }
      Notification.permission = "\(permission)";
      let attente = null;
      Notification.requestPermission = () => new Promise(ok => { attente = ok; pont.postMessage({ type: "permission" }); });
      window.__monClaudePermission = p => { Notification.permission = p; if (attente) { attente(p); attente = null; } };
      window.__monClaudeClic = tag => { const n = ouvertes.get(tag); if (n && n.onclick) n.onclick(); };
      window.Notification = Notification;
      // Sélecteur de dossiers du Finder (vrai panneau macOS) : renvoie le chemin choisi, ou null si annulé.
      const choix = new Map(); let num = 0;
      window.monClaudeApp = { choisirDossier: () => new Promise(ok => { const n = ++num; choix.set(n, ok); pont.postMessage({ type: "choisirDossier", n }); }) };
      window.__monClaudeDossier = (n, chemin) => { const ok = choix.get(n); choix.delete(n); if (ok) ok(chemin); };
    })();
    """
}

// ---------------------------------------------------------------- application
final class Appli: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate, WKScriptMessageHandler,
                   WKDownloadDelegate, UNUserNotificationCenterDelegate, NSWindowDelegate {
    let serveur = Serveur()
    var fenetre: NSWindow!
    var web: WKWebView!
    var poignee: Poignee!
    var pret = false
    /// Hauteur de la barre de titre (les boutons de la fenêtre) ; 0 en plein écran.
    var hauteurBarre: CGFloat { fenetre.styleMask.contains(.fullScreen) ? 0 : fenetre.frame.height - fenetre.contentLayoutRect.height }
    func appliquerBarre() {
        poignee.frame = NSRect(x: 0, y: fenetre.contentView!.bounds.height - hauteurBarre, width: fenetre.contentView!.bounds.width, height: hauteurBarre)
        poignee.isHidden = hauteurBarre == 0
        web.evaluateJavaScript("document.documentElement.style.setProperty('--barre-titre', '\(Int(hauteurBarre))px')")
    }
    func windowDidEnterFullScreen(_ n: Notification) { appliquerBarre() }
    func windowDidExitFullScreen(_ n: Notification) { appliquerBarre() }

    func applicationDidFinishLaunching(_ n: Notification) {
        construireMenu()
        fenetre = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1280, height: 860),
                           styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView], backing: .buffered, defer: false)
        fenetre.title = "Mon Claude"
        fenetre.titlebarAppearsTransparent = true
        fenetre.titleVisibility = .hidden  // le logo de la page suffit
        fenetre.backgroundColor = NSColor(red: 0.09, green: 0.09, blue: 0.10, alpha: 1)
        fenetre.minSize = NSSize(width: 720, height: 520)
        fenetre.isReleasedWhenClosed = false
        fenetre.delegate = self
        fenetre.center()
        fenetre.setFrameAutosaveName("MonClaudeFenetre")
        let centre = UNUserNotificationCenter.current()
        centre.delegate = self
        centre.getNotificationSettings { reglages in
            let p: String
            switch reglages.authorizationStatus {
            case .authorized, .provisional: p = "granted"
            case .denied: p = "denied"
            default: p = "default"
            }
            DispatchQueue.main.async { self.creerWeb(permission: p) }
        }
    }

    func creerWeb(permission: String) {
        let conf = WKWebViewConfiguration()
        conf.userContentController.addUserScript(WKUserScript(source: scriptNotifications(permission: permission), injectionTime: .atDocumentStart, forMainFrameOnly: true))
        // signale à la page qu'elle est dans l'app (la CSS laisse la place des boutons de la fenêtre)
        conf.userContentController.addUserScript(WKUserScript(source: "document.documentElement.classList.add('app-mac'); document.documentElement.style.setProperty('--barre-titre', '\(Int(hauteurBarre))px');",
                                                              injectionTime: .atDocumentStart, forMainFrameOnly: true))
        conf.userContentController.add(self, name: "monclaude")
        conf.preferences.setValue(true, forKey: "developerExtrasEnabled")  // clic droit → Inspecter (diagnostic)
        web = WKWebView(frame: .zero, configuration: conf)
        web.uiDelegate = self
        web.navigationDelegate = self
        web.setValue(false, forKey: "drawsBackground")
        let conteneur = NSView()
        fenetre.contentView = conteneur
        web.frame = conteneur.bounds
        web.autoresizingMask = [.width, .height]
        conteneur.addSubview(web)
        poignee = Poignee()
        poignee.autoresizingMask = [.width, .minYMargin]
        conteneur.addSubview(poignee)  // au-dessus de la page
        appliquerBarre()
        attente("Démarrage de Mon Claude…")
        fenetre.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        DispatchQueue.global(qos: .userInitiated).async {
            do {
                try self.serveur.demarrer { m in DispatchQueue.main.async { self.attente(m) } }
                DispatchQueue.main.async { self.pret = true; self.web.load(URLRequest(url: URL_DASH)) }
            } catch {
                DispatchQueue.main.async { self.attente("\(error)", erreur: true) }
                if AUTOTEST { print("AUTOTEST ECHEC \(error)"); DispatchQueue.main.async { NSApp.terminate(nil) } }
            }
        }
    }

    func attente(_ message: String, erreur: Bool = false) {
        let m = message.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;")
        web.loadHTMLString("""
        <html><body style="margin:0;height:100vh;display:grid;place-items:center;background:#17171a;color:#e8e6e3;font:15px -apple-system">
        <div style="text-align:center;max-width:520px;padding:24px">
        <div style="width:56px;height:56px;margin:0 auto 20px;border-radius:50%;background:radial-gradient(circle at 35% 35%,#ffd27a,#e39a2d 60%,#8a4f10);\(erreur ? "" : "animation:p 1.6s ease-in-out infinite")"></div>
        <p style="\(erreur ? "color:#ff8a80" : "")">\(m)</p></div>
        <style>@keyframes p{50%{transform:scale(.85);opacity:.7}}@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>
        </body></html>
        """, baseURL: nil)
    }

    // ------------------------------------------------ menus et raccourcis
    func construireMenu() {
        let barre = NSMenu()
        func menu(_ titre: String, _ items: [NSMenuItem]) { let i = NSMenuItem(); i.submenu = NSMenu(title: titre); items.forEach { i.submenu!.addItem($0) }; barre.addItem(i) }
        func item(_ t: String, _ a: Selector?, _ k: String, _ m: NSEvent.ModifierFlags = .command) -> NSMenuItem {
            let i = NSMenuItem(title: t, action: a, keyEquivalent: k); i.keyEquivalentModifierMask = m; return i
        }
        menu("Mon Claude", [item("À propos de Mon Claude", #selector(NSApplication.orderFrontStandardAboutPanel(_:)), ""), .separator(),
                            item("Masquer Mon Claude", #selector(NSApplication.hide(_:)), "h"),
                            item("Masquer les autres", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]), .separator(),
                            item("Quitter Mon Claude", #selector(NSApplication.terminate(_:)), "q")])
        menu("Édition", [item("Annuler", Selector(("undo:")), "z"), item("Rétablir", Selector(("redo:")), "z", [.command, .shift]), .separator(),
                         item("Couper", #selector(NSText.cut(_:)), "x"), item("Copier", #selector(NSText.copy(_:)), "c"),
                         item("Coller", #selector(NSText.paste(_:)), "v"), item("Tout sélectionner", #selector(NSText.selectAll(_:)), "a")])
        menu("Présentation", [item("Recharger", #selector(recharger), "r"), .separator(),
                              item("Taille réelle", #selector(zoomNormal), "0"), item("Agrandir", #selector(zoomPlus), "+"),
                              item("Réduire", #selector(zoomMoins), "-"), .separator(),
                              item("Plein écran", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control])])
        menu("Fenêtre", [item("Placer dans le Dock", #selector(NSWindow.performMiniaturize(_:)), "m"),
                         item("Fermer la fenêtre", #selector(NSWindow.performClose(_:)), "w")])
        NSApp.mainMenu = barre
    }
    @objc func recharger() { if pret { web.load(URLRequest(url: URL_DASH)) } }
    @objc func zoomNormal() { web.pageZoom = 1 }
    @objc func zoomPlus() { web.pageZoom = min(web.pageZoom + 0.1, 2) }
    @objc func zoomMoins() { web.pageZoom = max(web.pageZoom - 0.1, 0.6) }

    // Fermer la fenêtre ne quitte pas : le serveur garde les conversations en cours ; le Dock la rouvre.
    func applicationShouldHandleReopen(_ s: NSApplication, hasVisibleWindows: Bool) -> Bool { fenetre.makeKeyAndOrderFront(nil); return true }
    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { false }
    func applicationWillTerminate(_ n: Notification) { serveur.arreter() }

    // ------------------------------------------------ navigation : rester sur le dashboard, le reste au navigateur
    func estDashboard(_ u: URL?) -> Bool { guard let u = u else { return false }; return u.scheme == "about" || (u.host == "127.0.0.1" && u.port == PORT) }

    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if a.shouldPerformDownload { return decisionHandler(.download) }
        if !estDashboard(a.request.url), let u = a.request.url, a.navigationType == .linkActivated || a.targetFrame == nil {
            NSWorkspace.shared.open(u); return decisionHandler(.cancel)
        }
        decisionHandler(.allow)
    }
    func webView(_ w: WKWebView, decidePolicyFor r: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        let piece = ((r.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition") ?? "").lowercased().hasPrefix("attachment")
        decisionHandler(piece || !r.canShowMIMEType ? .download : .allow)
    }
    func webView(_ w: WKWebView, navigationAction: WKNavigationAction, didBecome d: WKDownload) { d.delegate = self }
    func webView(_ w: WKWebView, navigationResponse: WKNavigationResponse, didBecome d: WKDownload) { d.delegate = self }
    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = a.request.url { if estDashboard(u) { w.load(a.request) } else { NSWorkspace.shared.open(u) } }
        return nil  // target=_blank : jamais de seconde fenêtre WebKit
    }
    func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
        guard AUTOTEST, pret, w.url?.host == "127.0.0.1" else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) {
            // bas des boutons de la fenêtre, mesuré depuis le haut (à comparer à la position du logo dans la page)
            let b = self.fenetre.standardWindowButton(.zoomButton)!
            let basBoutons = Int(self.fenetre.frame.height - b.convert(b.bounds, to: nil).minY)
            let js = """
            JSON.stringify({ basBoutons: \(basBoutons), barre: \(Int(self.hauteurBarre)), hautLogo: Math.round(document.querySelector('.logo').getBoundingClientRect().top),
              titre: document.title, menu: document.querySelectorAll('#menu .it').length, widgets: document.querySelectorAll('.w').length,
              notification: typeof Notification, finder: typeof window.monClaudeApp?.choisirDossier, permission: Notification.permission, erreur: document.querySelector('.erreur-txt')?.textContent || null })
            """
            w.evaluateJavaScript(js) { r, e in
                print("AUTOTEST \(r as? String ?? "erreur JS : \(String(describing: e))")"); fflush(stdout)
                NSApp.terminate(nil)
            }
        }
    }

    // ------------------------------------------------ téléchargements → dossier Téléchargements
    func download(_ d: WKDownload, decideDestinationUsing r: URLResponse, suggestedFilename nom: String, completionHandler: @escaping (URL?) -> Void) {
        let dossier = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask)[0]
        var cible = dossier.appendingPathComponent(nom)
        let base = cible.deletingPathExtension().lastPathComponent, ext = cible.pathExtension
        var i = 2
        while FileManager.default.fileExists(atPath: cible.path) {  // jamais écraser un fichier existant
            cible = dossier.appendingPathComponent("\(base) \(i)" + (ext.isEmpty ? "" : ".\(ext)")); i += 1
        }
        completionHandler(cible)
    }
    func downloadDidFinish(_ d: WKDownload) {
        if let u = d.progress.fileURL { NSWorkspace.shared.activateFileViewerSelecting([u]) }
    }
    func download(_ d: WKDownload, didFailWithError e: Error, resumeData: Data?) { alerte("Téléchargement impossible : \(e.localizedDescription)") }

    // ------------------------------------------------ alert / confirm / prompt / fichiers / micro
    func alerte(_ t: String) { let a = NSAlert(); a.messageText = t; a.runModal() }
    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping () -> Void) {
        alerte(m); completionHandler()
    }
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "OK"); a.addButton(withTitle: "Annuler")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }
    func webView(_ w: WKWebView, runJavaScriptTextInputPanelWithPrompt m: String, defaultText d: String?, initiatedByFrame f: WKFrameInfo,
                 completionHandler: @escaping (String?) -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "OK"); a.addButton(withTitle: "Annuler")
        let champ = NSTextField(frame: NSRect(x: 0, y: 0, width: 320, height: 24)); champ.stringValue = d ?? ""
        a.accessoryView = champ; a.window.initialFirstResponder = champ
        completionHandler(a.runModal() == .alertFirstButtonReturn ? champ.stringValue : nil)
    }
    func webView(_ w: WKWebView, runOpenPanelWith p: WKOpenPanelParameters, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let panneau = NSOpenPanel()
        panneau.allowsMultipleSelection = p.allowsMultipleSelection
        panneau.canChooseDirectories = false
        panneau.beginSheetModal(for: fenetre) { r in completionHandler(r == .OK ? panneau.urls : nil) }
    }
    @available(macOS 12.0, *)
    func webView(_ w: WKWebView, requestMediaCapturePermissionFor o: WKSecurityOrigin, initiatedByFrame f: WKFrameInfo,
                 type: WKMediaCaptureType, decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        // micro de la dictée : seulement pour le dashboard lui-même ; macOS demande en plus son accord la première fois
        decisionHandler(o.host == "127.0.0.1" && o.port == PORT && type == .microphone ? .grant : .deny)
    }

    // ------------------------------------------------ notifications (pont)
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        guard let d = m.body as? [String: Any], let type = d["type"] as? String else { return }
        let centre = UNUserNotificationCenter.current()
        switch type {
        case "permission":
            centre.requestAuthorization(options: [.alert, .sound]) { ok, _ in
                DispatchQueue.main.async { self.web.evaluateJavaScript("window.__monClaudePermission('\(ok ? "granted" : "denied")')") }
            }
        case "notif":
            let contenu = UNMutableNotificationContent()
            contenu.title = String((d["titre"] as? String ?? "Mon Claude").prefix(120))
            contenu.body = String((d["corps"] as? String ?? "").prefix(300))
            contenu.sound = .default
            let tag = String((d["tag"] as? String ?? UUID().uuidString).prefix(200))
            contenu.userInfo = ["tag": tag]
            centre.add(UNNotificationRequest(identifier: tag, content: contenu, trigger: nil))
        case "choisirDossier":
            let n = d["n"] as? Int ?? 0
            let panneau = NSOpenPanel()
            panneau.canChooseDirectories = true
            panneau.canChooseFiles = false
            panneau.allowsMultipleSelection = false
            panneau.canCreateDirectories = false
            panneau.prompt = "Donner accès"
            panneau.message = "Choisis le dossier auquel Claude aura accès (lecture et écriture)."
            panneau.directoryURL = FileManager.default.homeDirectoryForCurrentUser
            panneau.beginSheetModal(for: fenetre) { r in
                var chemin = "null"
                if r == .OK, let u = panneau.url, let data = try? JSONSerialization.data(withJSONObject: [u.path]),
                   let texte = String(data: data, encoding: .utf8) { chemin = "\(texte)[0]" }
                self.web.evaluateJavaScript("window.__monClaudeDossier(\(n), \(chemin))")
            }
        case "fermer":
            if let tag = d["tag"] as? String { centre.removeDeliveredNotifications(withIdentifiers: [tag]) }
        default: break
        }
    }
    func userNotificationCenter(_ c: UNUserNotificationCenter, willPresent n: UNNotification,
                                withCompletionHandler h: @escaping (UNNotificationPresentationOptions) -> Void) { h([.banner, .sound]) }
    func userNotificationCenter(_ c: UNUserNotificationCenter, didReceive r: UNNotificationResponse, withCompletionHandler h: @escaping () -> Void) {
        let tag = r.notification.request.content.userInfo["tag"] as? String ?? ""
        DispatchQueue.main.async {
            self.fenetre.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)
            if let data = try? JSONSerialization.data(withJSONObject: [tag]), let s = String(data: data, encoding: .utf8) {
                self.web.evaluateJavaScript("window.__monClaudeClic(\(s)[0])")
            }
            h()
        }
    }
}

let app = NSApplication.shared
let delegue = Appli()
app.delegate = delegue
app.setActivationPolicy(.regular)
app.run()

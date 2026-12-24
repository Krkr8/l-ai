import XCTest

/// L-Ai in the Safari of an iPhone and on its Home Screen, used with a finger. `tests/iphone/run.mjs` starts the
/// computer that it connects to and says where the page is.
final class PhoneTests: XCTestCase {
  let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
  let home = XCUIApplication(bundleIdentifier: "com.apple.springboard")
  /// What the Home Screen opens is a process of its own.
  let web = XCUIApplication(bundleIdentifier: "com.apple.webapp")

  override func setUp() { continueAfterFailure = false }

  func picture(_ name: String) {
    let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
    shot.name = name
    shot.lifetime = .keepAlways
    add(shot)
  }

  func text(_ words: String, in app: XCUIApplication) -> XCUIElement {
    app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS[c] %@", words)).firstMatch
  }

  /// Fails with a picture and with everything that is on the screen.
  func wait(_ one: XCUIElement, _ seconds: TimeInterval = 20, _ what: String, in app: XCUIApplication) {
    if one.waitForExistence(timeout: seconds) { return }
    picture("missing \(what)")
    let tree = XCTAttachment(string: app.debugDescription)
    tree.name = "missing \(what), the screen"
    tree.lifetime = .keepAlways
    add(tree)
    XCTFail("\(what) isn't there")
  }

  /// The address with a code that nobody has used yet.
  func address() throws -> URL {
    let from = try XCTUnwrap(URL(string: try XCTUnwrap(ProcessInfo.processInfo.environment["L_AI_AT"])))
    return try XCTUnwrap(URL(string: try String(contentsOf: from, encoding: .utf8)))
  }

  /// Safari explains its buttons once, in a bubble that keeps every tap from them.
  func closeTip() {
    let close = safari.buttons["xmark.circle.fill"].firstMatch
    if close.exists { close.tap(); sleep(1) }
  }

  /// Taps until the next thing is there: a new iPhone is slow, and a tip may take the first tap.
  func tap(_ one: XCUIElement, until next: XCUIElement, _ what: String, in app: XCUIApplication) {
    for _ in 1...4 {
      closeTip()
      if one.exists && one.isHittable { one.tap() }
      if next.waitForExistence(timeout: 12) { return }
    }
    wait(next, 1, what, in: app)
  }

  /// A new iPhone explains its keyboard before the first word.
  func write(_ words: String, into box: XCUIElement, of app: XCUIApplication) {
    box.tap()
    let tip = app.buttons["Continue"].firstMatch
    if tip.waitForExistence(timeout: 3) { tip.tap(); sleep(1) }
    box.typeText(words)
  }

  func testHomeScreen() throws {
    safari.launch()
    safari.open(try address())
    wait(text("Put L-Ai on your Home Screen", in: safari), 60, "the offer", in: safari)
    picture("1 offer")

    // Newer iPhones keep Share behind a button with three dots.
    let sharing = safari.buttons.matching(NSPredicate(format: "identifier == 'ShareButton' OR label BEGINSWITH 'Share'"))
      .firstMatch
    if !sharing.waitForExistence(timeout: 5) || !sharing.isHittable {
      let more = safari.buttons["MoreMenuButton"].firstMatch
      wait(more, 10, "the menu", in: safari)
      tap(more, until: sharing, "Share", in: safari)
    }
    // The page itself says "Add to Home Screen" too, within a sentence: only the entry has exactly this name.
    let named = { (names: [String]) in
      self.safari.descendants(matching: .any).matching(NSPredicate(format: "label IN %@", names)).firstMatch
    }
    let adding = named(["Add to Home Screen"])
    let all = named(["View More", "Edit Actions…", "Copy"])
    let sheet = safari.descendants(matching: .any)
      .matching(NSPredicate(format: "label IN {'Add to Home Screen', 'View More', 'Copy', 'AirDrop'}")).firstMatch
    tap(sharing, until: sheet, "what can be done with the page", in: safari)
    sleep(2)
    picture("share")
    if !adding.exists || !adding.isHittable {
      let more = named(["View More"])
      if more.exists && more.isHittable { more.tap() }
      sleep(2)
    }
    for _ in 1...3 where !adding.exists || !adding.isHittable {
      // On the sheet itself, not on the page behind it.
      let from = all.exists ? all.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
        : safari.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.8))
      from.press(forDuration: 0.05, thenDragTo: safari.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.2)))
      sleep(2)
    }
    wait(adding, 10, "Add to Home Screen", in: safari)
    let add = safari.buttons["Add"].firstMatch
    tap(adding, until: add, "Add", in: safari)
    // It is grey until the name and the icon are there.
    expectation(for: NSPredicate(format: "enabled == true"), evaluatedWith: add)
    waitForExpectations(timeout: 100)
    sleep(6)  // until then it is only a letter
    picture("2 adding")
    add.tap()

    let icon = home.icons["L-Ai"].firstMatch
    if !icon.waitForExistence(timeout: 10) && add.exists && add.isHittable { add.tap() }
    wait(icon, 20, "the icon", in: home)
    sleep(2)
    picture("3 home")
    icon.tap()
    let box = web.textViews.firstMatch
    wait(box, 60, "the message box", in: web)
    sleep(1)
    picture("4 open")

    write("Hello from the Home Screen", into: box, of: web)
    sleep(1)
    picture("5 keyboard")
    web.buttons["Send"].firstMatch.tap()
    let answer = web.staticTexts.matching(NSPredicate(format: "label CONTAINS 'Hello from the Home Screen'"))
    let twice = NSPredicate(format: "count >= 2")
    expectation(for: twice, evaluatedWith: answer)
    waitForExpectations(timeout: 30)
    sleep(1)
    picture("6 answer")

    // In the pocket for a while, and back.
    XCUIDevice.shared.press(.home)
    sleep(25)
    icon.tap()
    wait(answer.firstMatch, 30, "the chat after the pocket", in: web)
    sleep(3)
    XCTAssertFalse(text("Connecting to L-Ai again", in: web).exists)
    picture("7 back")

    // Ended, and opened anew: the Home Screen opens the same address with the used code.
    web.terminate()
    home.activate()
    wait(icon, 10, "the icon again", in: home)
    let began = Date()
    icon.tap()
    wait(web.textViews.firstMatch, 60, "the message box again", in: web)
    print("opened again in \(Date().timeIntervalSince(began)) s")
    sleep(1)
    picture("8 opened again")
  }
  func testInSafari() throws {
    safari.launch()
    safari.open(try address())
    let page = safari.webViews.firstMatch
    let here = page.buttons["Use it here in Safari"].firstMatch
    wait(here, 60, "the offer", in: safari)
    let box = page.textViews.firstMatch
    tap(here, until: box, "the message box", in: safari)
    sleep(1)
    picture("s1 open")
    closeTip()
    write("Hello from Safari", into: box, of: safari)
    sleep(1)
    picture("s2 keyboard")
    page.buttons["Send"].firstMatch.tap()
    let answer = page.staticTexts.matching(NSPredicate(format: "label CONTAINS 'Hello from Safari'"))
    expectation(for: NSPredicate(format: "count >= 2"), evaluatedWith: answer)
    waitForExpectations(timeout: 30)
    sleep(1)
    picture("s3 answer")

    XCUIDevice.shared.press(.home)
    sleep(25)
    safari.activate()
    wait(answer.firstMatch, 30, "the chat after the pocket", in: safari)
    sleep(3)
    XCTAssertFalse(text("Connecting to L-Ai again", in: safari).exists)
    picture("s4 back")
  }
}

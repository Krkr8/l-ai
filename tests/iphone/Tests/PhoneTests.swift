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

  func testHomeScreen() throws {
    let address = try XCTUnwrap(ProcessInfo.processInfo.environment["L_AI_AT"])
    safari.launch()
    safari.open(try XCTUnwrap(URL(string: address)))
    wait(text("Put L-Ai on your Home Screen", in: safari), 60, "the offer", in: safari)
    picture("1 offer")

    // Newer iPhones keep Share behind a button with three dots.
    let share = safari.buttons["ShareButton"].firstMatch
    if !share.waitForExistence(timeout: 5) || !share.isHittable {
      let more = safari.buttons.matching(NSPredicate(format: "identifier CONTAINS 'More' OR label CONTAINS 'More'"))
      wait(more.firstMatch, 5, "the menu", in: safari)
      more.firstMatch.tap()
    }
    let sharing = safari.buttons.matching(NSPredicate(format: "identifier == 'ShareButton' OR label BEGINSWITH 'Share'"))
    wait(sharing.firstMatch, 10, "Share", in: safari)
    sharing.firstMatch.tap()
    // The page itself says "Add to Home Screen" too, within a sentence: only the entry has exactly this name.
    let adding = safari.descendants(matching: .any).matching(NSPredicate(format: "label == 'Add to Home Screen'"))
      .firstMatch
    if !adding.waitForExistence(timeout: 10) || !adding.isHittable {
      picture("share")
      let all = safari.descendants(matching: .any).matching(NSPredicate(format: "label IN {'View More', 'More'}"))
      if let one = all.allElementsBoundByIndex.last(where: { $0.isHittable }) { one.tap() }
      if !adding.waitForExistence(timeout: 5) || !adding.isHittable { safari.swipeUp() }
    }
    wait(adding, 10, "Add to Home Screen", in: safari)
    adding.tap()
    let add = safari.buttons["Add"].firstMatch
    wait(add, 20, "Add", in: safari)
    picture("2 adding")
    add.tap()

    let icon = home.icons["L-Ai"].firstMatch
    wait(icon, 20, "the icon", in: home)
    sleep(2)
    picture("3 home")
    icon.tap()
    let box = web.textViews.firstMatch
    wait(box, 60, "the message box", in: web)
    sleep(1)
    picture("4 open")

    box.tap()
    box.typeText("Hello from the Home Screen")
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
}

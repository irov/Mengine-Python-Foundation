# Working in Framework2

## Python runtime and style

Game and framework scripts run in the Python 2 interpreter embedded in Mengine. Use Python 2 forms such as `dict.iteritems()`, `u""` for Unicode text and `%` or `str.format()` formatting. Python 3 syntax such as f-strings fails there. Desktop build tools, such as the XLSX exporter in `Bin2`, run on Python 3.

The [Mengine Codestyle](https://github.com/irov/Mengine/wiki/Codestyle#functions-definitions) is written for C++. Its function rules take this form in our Python:

- Check each condition that ends the work first and return at once. Keep the main path after the guards.
- Compare a boolean explicitly with `is True` or `is False`, and `None` with `is None`. Reserve `not value` for a value that may be empty, such as a missing price string.
- Give each independent condition its own guard so the one that exits is visible. Don't join sequential calls that can fail with `and` or `or`.
- Return a boolean result through a guard that returns `False`, followed by `return True`. Store any other call result in a named local before returning it.

New code names classes in PascalCase, one class per module of the same name, and methods in camelCase. `_name` marks an internal method or a hook for subclasses, and `__name` a private method. Observer callbacks are named `_onEvent` or `_cbEvent`. Locals use snake_case and module constants UPPER_SNAKE_CASE.

## Framework contracts

- In Mengine, `ConstString` is a string. Pass `Mengine.getLocale()` and other `ConstString` values directly without wrapping them in `str()`. To save a locale with `changeCurrentAccountSettingString`, use `Mengine.getLocaleForLanguage(locale)` because the setter requires a Python 2 byte string.
- Give each engine event key its own callback named after the key. Match the parameters sent by the engine and put shared behavior in a helper called by the callbacks.
- A `Notification` observer returns a `bool`: `False` keeps the observer and `True` removes it after the call. `Notification.notify` logs any other value.
- A new notification name is registered with `Notificator.addIdentities` in the `__init__.py` of the package that publishes it: `Foundation` in Framework2, `HOPA` in Framework3 or `Game` in WisbeyMystery.
- An entity adds observers in `_onActivate` and removes them in `_onDeactivate`. `System.addObserver` and the monetization `BaseComponent.addObserver` remove their observers when the owner stops or cleans up.
- A caught exception is logged with `Trace.log_exception`, which appends the traceback. `Trace.log` reports an error without an exception.

## The Zen of Python

The text below is printed by `import this`. [PEP 20](https://peps.python.org/pep-0020/), [Дзен Python](https://ru.wikipedia.org/wiki/%D0%94%D0%B7%D0%B5%D0%BD_Python).

```text
The Zen of Python, by Tim Peters

Beautiful is better than ugly.
Explicit is better than implicit.
Simple is better than complex.
Complex is better than complicated.
Flat is better than nested.
Sparse is better than dense.
Readability counts.
Special cases aren't special enough to break the rules.
Although practicality beats purity.
Errors should never pass silently.
Unless explicitly silenced.
In the face of ambiguity, refuse the temptation to guess.
There should be one-- and preferably only one --obvious way to do it.
Although that way may not be obvious at first unless you're Dutch.
Now is better than never.
Although never is often better than *right* now.
If the implementation is hard to explain, it's a bad idea.
If the implementation is easy to explain, it may be a good idea.
Namespaces are one honking great idea -- let's do more of those!
```

## Applying the Zen in our code

Each note starts with the principle it applies.

1. **Beautiful is better than ugly.** Match the names, formatting and layout of the surrounding Python code so a change reads naturally with its callers.
2. **Explicit is better than implicit.** Give each notification callback the named parameters its publisher supplies. Register separate callbacks for events with different payloads. Pass `None` explicitly for an empty field in a defined payload.
3. **Simple is better than complex.** Reuse the existing method, event or task when it already owns the required behavior.
4. **Complex is better than complicated.** Keep independent state and policy in their owning components. Express each required state transition directly.
5. **Flat is better than nested.** Check each independent condition in a separate guard with an early `return` or `continue`. Keep each condition on one line and keep the main path flat.
6. **Sparse is better than dense.** Write separate statements for lookups, decisions and state changes when combining them would hide an outcome or make a check harder to debug.
7. **Readability counts.** Name values for what they mean in the feature. A pending restoration and a missing price describe different states.
8. **Special cases aren't special enough to break the rules.** Apply the same contracts to every affected caller. Keep deliberate platform or feature differences at the boundary that owns them.
9. **Although practicality beats purity.** Use the actual framework entry points and the Python 2 runtime. Choose the simplest structure that preserves the required behavior.
10. **Errors should never pass silently.** Handle failures where they can be understood. Preserve the original error when logging a failure.
11. **Unless explicitly silenced.** Give expected failures an explicit outcome. Explain intentional suppression when the reason is otherwise hard to see.
12. **In the face of ambiguity, refuse the temptation to guess.** Trace the actual publishers, callers and data before choosing a contract. Resolve material ambiguity before changing behavior.
13. **There should be one obvious way to do it.** Give each rule one owner and one normal update path. Let consumers use its result.
14. **That way may not be obvious at first.** Read an existing implementation and its callers when the project's established path is unclear.
15. **Now is better than never.** Fix a confirmed issue within the requested scope while its cause and affected call paths are understood.
16. **Although never is often better than *right* now.** Tie effects to the right lifecycle. Publish saved state after a successful commit and remove observers when their owner deactivates.
17. **If the implementation is hard to explain, it's a bad idea.** Revisit the responsibilities and conditions before adding another branch or flag.
18. **If the implementation is easy to explain, it may be a good idea.** Verify the straightforward implementation through the normal entry points, callback payloads and relevant failure paths.
19. **Namespaces are one honking great idea.** Use the owning class or module for shared APIs. Keep established framework bindings such as `Mengine` and `Notificator` explicit.

## Before finishing

Review each changed Python path against these principles and contracts, including changes in Framework2 and Framework3. Check each callback's parameters against its publisher and its return value against the observer contract. Check that the changed syntax runs on Python 2. Exercise the state transitions changed by the diff.

## Examples in Framework2

- `SystemMonetization` owns purchase delivery. `onDelayedPurchaseReleased(product_id)` reports the persisted transition after a successful commit.
- Store adapters read the price returned by the store. `MonetizationManager` applies the storefront response and updates the shared product state.

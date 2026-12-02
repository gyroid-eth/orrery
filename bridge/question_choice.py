"""Pure rules for question selections and editor transitions."""


def valid_choice(choice):
    if type(choice) is int:
        return 0 <= choice <= 9
    return (isinstance(choice, list) and 1 <= len(choice) <= 9
            and all(type(item) is int and 1 <= item <= 9 for item in choice)
            and choice == sorted(set(choice)))


def same_question(before, after):
    """Compare the logical question across the choice-to-free-text transition."""
    if after is None:
        return False
    fields = ('harness', 'body', 'position', 'count')
    if before['multiple'] != after['multiple']:
        # dsh omits the multi-select hint in an empty write-in editor. With
        # no options checked, that editor looks the same in both modes.
        if not (before['harness'] == 'dsh' and before['multiple']
                and before['mode'] == 'choice' and after['mode'] == 'other'):
            return False

    def options(view):
        return [(option['id'], option['label'], option.get('description'))
                for option in view['choices'] if not option.get('other')]
    return all(before[key] == after[key] for key in fields) and options(before) == options(after)

"""Load repository playbooks with Ansible's template trust and conditional rules."""

from ansible.parsing.dataloader import DataLoader


def load_playbook(path):
    return DataLoader().load_from_file(str(path), trusted_as_template=True)


def conditions_pass(templar, expressions):
    if not isinstance(expressions, list):
        expressions = [expressions]
    return all(templar.evaluate_conditional(expression) for expression in expressions)

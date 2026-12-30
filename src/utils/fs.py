import os

import yaml
from pydantic import BaseModel


class ReadableDumper(yaml.SafeDumper):
    """Writes Mermaid lines as readable blocks instead of one long quoted string."""


def represent_text(dumper, text):
    return dumper.represent_scalar("tag:yaml.org,2002:str", text, style="|" if "\n" in text else None)


ReadableDumper.add_representer(str, represent_text)


def load_file(path):
    with open(path, "r", encoding="utf-8") as file:
        return file.read()


def to_yaml(content):
    if isinstance(content, BaseModel):
        content = content.model_dump(exclude_none=True)
    return yaml.dump(content, Dumper=ReadableDumper, sort_keys=False, allow_unicode=True, width=1000)


def save_yaml(path, content):
    """Write to a temporary file first, so a stopped run never leaves half a file."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as file:
        file.write(to_yaml(content))
    os.replace(path + ".tmp", path)


def read_yaml(path, schema):
    """Load a YAML file and check it against a Pydantic schema."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"'{path}' was not found")
    return schema.model_validate(yaml.safe_load(load_file(path)) or {})

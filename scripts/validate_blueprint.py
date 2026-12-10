"""Validate against a downloaded official Render JSON Schema."""
import json, sys
import yaml
from jsonschema import validate
with open('render.yaml') as stream: blueprint=yaml.safe_load(stream)
with open(sys.argv[1]) as stream: schema=json.load(stream)
validate(blueprint,schema)
print('Render Blueprint schema validation passed')

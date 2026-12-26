import fs from "node:fs";
const {
  components: { schemas },
} = JSON.parse(fs.readFileSync("../docs/openapi.json", "utf8"));
for (const schema of Object.values(schemas)) {
  delete schema.description;
  for (const field of Object.values(schema.properties || {})) {
    delete field.description;
    delete field.title;
  }
}
fs.writeFileSync("src/schema.json", JSON.stringify(schemas, null, 2) + "\n");

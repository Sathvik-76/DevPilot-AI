export function download(name: string, text: string) {
  // The browser already has the text, so it makes the file itself and asks the server for nothing.
  const address = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
  const link = document.createElement("a");
  link.href = address;
  link.download = name;
  link.click();
  URL.revokeObjectURL(address);
}

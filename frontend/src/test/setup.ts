import "@testing-library/jest-dom/vitest";
import "../i18n";
import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";

// Account pages load on demand (React.lazy): under a full parallel run, the first
// transform of a chunk can exceed the default 1 s of findBy*/waitFor.
configure({ asyncUtilTimeout: 5000 });

// jsdom lacks Blob.arrayBuffer; keep the same browser file-validation path in tests.
if (!Blob.prototype.arrayBuffer) {
  Blob.prototype.arrayBuffer = function () {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result as ArrayBuffer);
      reader.onerror = reject;
      reader.readAsArrayBuffer(this);
    });
  };
}
afterEach(cleanup);

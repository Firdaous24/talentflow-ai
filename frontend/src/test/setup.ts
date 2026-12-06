import "@testing-library/jest-dom/vitest";
import "../i18n";
import { cleanup, configure } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { fakeClerk } from "./clerkMock";

// Identity is Clerk's (ADR 0001): tests use a stand-in, and a fictional publishable key.
vi.mock("@clerk/react", () => import("./clerkMock"));
vi.mock("@clerk/react/errors", () => import("./clerkMock"));
vi.mock("@clerk/clerk-js", () => ({ Clerk: class {} }));
vi.mock("@clerk/ui", () => ({ ui: {} }));
vi.mock("../auth/runtime", () => ({ loadRuntimeConfig: async () => ({ clerkPublishableKey: "pk_test_ZmljdGlvbmFsLWluc3RhbmNlLmNsZXJrLmFjY291bnRzLmRldiQ" }) }));
beforeEach(() => fakeClerk.reset());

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

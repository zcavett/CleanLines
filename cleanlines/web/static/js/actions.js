// Running something against the API from a button, and telling the user how it went.

import { showError, showMessage } from "./dom.js";
import { refresh } from "./main.js";

export async function act(action, successText) {
  try {
    await action();
    await refresh();
    showMessage(successText);
  } catch (error) {
    showError(error);
  }
}

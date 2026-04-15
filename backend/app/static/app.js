const apiBase = '';

async function loadHealth() {
  const res = await fetch('/api/health');
  const data = await res.json();
  document.getElementById('health-status').textContent = data.status;
  document.getElementById('provider-status').textContent = data.llm_provider || '-';
  const stats = await fetch('/api/stats').then(r => r.json()).catch(() => null);
  document.getElementById('doc-count').textContent = stats ? stats.documents_in_store : '-';
}

async function callJson(endpoint, payload) {
  const res = await fetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return await res.json();
}

function bindButton(buttonId, inputId, outputId, endpoint) {
  document.getElementById(buttonId).addEventListener('click', async () => {
    const content = document.getElementById(inputId).value.trim();
    const output = document.getElementById(outputId);
    if (!content) {
      output.textContent = 'Enter a prompt first.';
      return;
    }
    output.textContent = 'Working...';
    try {
      const data = await callJson(endpoint, {
        messages: [{ role: 'user', content }],
      });
      output.textContent = JSON.stringify(data, null, 2);
    } catch (error) {
      output.textContent = String(error);
    }
  });
}

loadHealth();
bindButton('chat-send', 'chat-input', 'chat-output', '/api/chat');
bindButton('sql-send', 'sql-input', 'sql-output', '/api/v1/sql/chat');
bindButton('rest-send', 'rest-input', 'rest-output', '/api/v1/rest/chat');

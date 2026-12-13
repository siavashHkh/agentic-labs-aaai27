const form = document.querySelector('.tour-form');
const submit = form.querySelector('button[type="submit"]');
const status = form.querySelector('[role="status"]');
const endpoint = form.dataset.endpoint;
const tours = {
  1: 'Group 1, 9:30–10:30 a.m.',
  2: 'Group 2, 10:45–11:45 a.m.',
};

function showAvailability(state) {
  submit.disabled = state !== 'open';
  const messages = {
    open: 'Places are available.',
    full: 'The tour is full.',
    closed: 'Registration has closed.',
  };
  status.textContent = messages[state] ?? 'Registration is temporarily unavailable.';
}

async function checkAvailability() {
  try {
    const response = await fetch(endpoint, { cache: 'no-store', signal: AbortSignal.timeout(10000) });
    if (!response.ok) throw new Error('Availability request failed');
    showAvailability((await response.json()).state);
  } catch {
    submit.disabled = false;
    status.textContent = 'Availability couldn’t be checked. You can try submitting the form.';
  }
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  submit.disabled = true;
  status.textContent = 'Saving your registration…';

  const fields = new FormData(form);
  const details = {
    name: fields.get('name'),
    email: fields.get('email'),
    optionalVisit: fields.has('optionalVisit'),
  };

  try {
    const response = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(details),
      signal: AbortSignal.timeout(15000),
    });
    const result = await response.json();

    if (response.ok && tours[result.group]) {
      status.textContent = result.status === 'duplicate'
        ? `You’re already registered for ${tours[result.group]} Montréal time.`
        : `You’re registered for ${tours[result.group]} Montréal time.`;
      form.reset();
      return;
    }
    if (['closed', 'full'].includes(result.status)) {
      showAvailability(result.status);
      return;
    }
    status.textContent = result.status === 'invalid'
      ? 'Please check your name and email address.'
      : result.status === 'duplicate'
        ? 'This email is already registered. Use the same name to see your group.'
        : 'Registration couldn’t be confirmed. Please try again.';
  } catch {
    status.textContent = 'Registration couldn’t be confirmed. Please try again.';
  }
  submit.disabled = false;
});

checkAvailability();

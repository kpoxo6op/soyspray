for (const choices of document.querySelectorAll('.choice')) {
    const explanation = choices.nextElementSibling;
    explanation.hidden = true;
    const buttons = [...choices.querySelectorAll('button')];
    const answer = Number(choices.dataset.answer);
    const feedback = document.createElement('strong');
    explanation.prepend(feedback);
    buttons.forEach((button, i) => button.addEventListener('click', () => {
        buttons.forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)));
        feedback.textContent = i===answer ? 'Yes.' : 'I’d choose “' + buttons[answer].textContent + '”.';
        explanation.hidden = false;
    }));
}

/**
 * QuickScale Auth Module JavaScript
 * Client-side form validation and UX enhancements
 */

document.addEventListener('DOMContentLoaded', function() {
    // Auto-dismiss flash messages after 5 seconds. The legacy shell class and
    // the kit message region are both matched so an older user-owned base.html
    // and the kit partials behave the same.
    const messages = document.querySelectorAll(
        '.qs-shell-alert, #qs-messages .qs-alert'
    );
    messages.forEach(function(message) {
        setTimeout(function() {
            message.style.opacity = '0';
            setTimeout(function() {
                message.remove();
            }, 300);
        }, 5000);
    });

    // Password strength indicator (basic)
    const passwordFields = document.querySelectorAll('input[type="password"]');
    passwordFields.forEach(function(field) {
        if (field.name.includes('password1') || field.name === 'new_password1') {
            field.addEventListener('input', function() {
                const strength = calculatePasswordStrength(this.value);
                updatePasswordStrength(this, strength);
            });
        }
    });

    // Email normalization
    const emailFields = document.querySelectorAll('input[type="email"]');
    emailFields.forEach(function(field) {
        field.addEventListener('blur', function() {
            this.value = this.value.toLowerCase().trim();
        });
    });

    // Confirm account deletion
    const deleteForm = document.querySelector('form[action*="delete"]');
    if (deleteForm) {
        deleteForm.addEventListener('submit', function(e) {
            if (!confirm('Are you absolutely sure you want to delete your account? This action cannot be undone.')) {
                e.preventDefault();
            }
        });
    }

    // Confirm removal of a secondary email address
    document.querySelectorAll('form[data-qs-auth-email-remove]').forEach(function(form) {
        form.addEventListener('submit', function(e) {
            if (!confirm('Do you really want to remove the selected email address?')) {
                e.preventDefault();
            }
        });
    });
});

/**
 * Calculate password strength
 */
function calculatePasswordStrength(password) {
    let strength = 0;

    if (password.length >= 8) strength++;
    if (password.length >= 12) strength++;
    if (/[a-z]/.test(password) && /[A-Z]/.test(password)) strength++;
    if (/\d/.test(password)) strength++;
    if (/[^a-zA-Z0-9]/.test(password)) strength++;

    return strength;
}

/**
 * Update password strength indicator
 *
 * The colour states are token-backed Tailwind utilities, so the indicator
 * needs no module stylesheet; ``@source`` scans this module folder and emits
 * them for the generated project.
 */
function updatePasswordStrength(field, strength) {
    // Remove existing indicator
    let indicator = field.parentElement.querySelector('[data-qs-auth-strength]');
    if (indicator) {
        indicator.remove();
    }

    // Add new indicator
    if (field.value.length > 0) {
        indicator = document.createElement('div');
        indicator.dataset.qsAuthStrength = '';
        indicator.className = 'mt-2 text-sm';

        if (strength < 2) {
            indicator.textContent = '⚠️ Weak password';
            indicator.classList.add('text-destructive');
        } else if (strength < 4) {
            indicator.textContent = '✓ Moderate password';
            indicator.classList.add('text-accent-foreground');
        } else {
            indicator.textContent = '✓ Strong password';
            indicator.classList.add('text-primary');
        }

        field.parentElement.appendChild(indicator);
    }
}

/**
 * Alpine.js component for the profile page.
 *
 * Loads current user info from the auth service and provides
 * a password-change form. Must be loaded as a deferred script
 * BEFORE Alpine.js initialises (see base.html).
 *
 * @returns {Object} Alpine.js component data
 */
function profileApp() {
    return {
        /** @type {boolean} */
        loading: true,
        /** @type {boolean} */
        submitting: false,
        /** @type {string|null} */
        error: null,
        /** @type {string|null} */
        successMessage: null,
        /** @type {Object} */
        userInfo: {},
        /** @type {{currentPassword: string, newPassword: string, confirmPassword: string}} */
        passwordForm: {
            currentPassword: '',
            newPassword: '',
            confirmPassword: ''
        },

        /**
         * Load current user information from the auth service.
         * @returns {Promise<void>}
         */
        async loadUserInfo() {
            this.loading = true;
            this.error = null;
            try {
                const resp = await authFetch('/api/auth/me');
                if (!resp.ok) {
                    throw new Error('Failed to load user information');
                }
                this.userInfo = await resp.json();
            } catch (err) {
                console.error('Failed to load user info:', err);
                this.error = err.message || 'Failed to load user information';
            } finally {
                this.loading = false;
            }
        },

        /**
         * Change the user's password.
         * @returns {Promise<void>}
         */
        async changePassword() {
            this.error = null;
            this.successMessage = null;

            if (this.passwordForm.newPassword !== this.passwordForm.confirmPassword) {
                this.error = 'New passwords do not match';
                return;
            }

            if (this.passwordForm.newPassword.length < 8) {
                this.error = 'Password must be at least 8 characters';
                return;
            }

            if (this.passwordForm.currentPassword === this.passwordForm.newPassword) {
                this.error = 'New password must be different from current password';
                return;
            }

            this.submitting = true;

            try {
                const resp = await authFetch('/api/auth/change-password', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        current_password: this.passwordForm.currentPassword,
                        new_password: this.passwordForm.newPassword
                    })
                });

                if (resp.status === 401) {
                    throw new Error('Current password is incorrect');
                }

                if (!resp.ok) {
                    const data = await resp.json().catch(() => null);
                    throw new Error(data?.detail || `Failed to change password (${resp.status})`);
                }

                this.successMessage = 'Password changed successfully';
                this.passwordForm = {
                    currentPassword: '',
                    newPassword: '',
                    confirmPassword: ''
                };

                setTimeout(() => {
                    this.successMessage = null;
                }, 5000);

            } catch (err) {
                console.error('Password change error:', err);
                this.error = err.message || 'Failed to change password';
            } finally {
                this.submitting = false;
            }
        }
    };
}

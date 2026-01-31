import { create } from 'zustand';
const useUserStore = create((set) => ({
  email: null,
  tenantId: null,
  isAuthenticated: false,
  setUser: (email, tenantId) => set({ email, tenantId, isAuthenticated: true }),
  logout: () => set({ email: null, tenantId: null, isAuthenticated: false }),
}));

export default useUserStore;

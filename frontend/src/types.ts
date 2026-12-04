export type Session = {
  access_token: string;
  user: {
    display_name: string;
    role: string;
    team?: string | null;
    experiment_arm?: string | null;
  };
};

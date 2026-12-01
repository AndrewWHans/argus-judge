"use client";

import { useEffect, useId, useState, type FC, type FormEvent } from "react";
import { AnchorIcon, ArrowLeftIcon, LoaderIcon, ShieldIcon } from "lucide-react";

import { LanguageMenu } from "@/components/language-menu";
import { Button } from "@/components/ui/button";
import { useAnalysis } from "@/hooks/use-analysis";
import { siteAnswers, useProfile } from "@/hooks/use-profile";
import { useT } from "@/lib/i18n";
import type { Profile, ProfileFields, SetupField } from "@/lib/review";
import { cn } from "@/lib/utils";

const ICONS: Record<string, typeof ShieldIcon> = {
  military_site_survey: ShieldIcon,
  commercial_ship: AnchorIcon,
};

const inputClass =
  "bg-background focus-visible:ring-ring/50 h-11 w-full rounded-lg border px-3 text-base outline-none focus-visible:ring-2 sm:text-sm";

const Field: FC<{ field: SetupField; value: string; onChange: (value: string) => void }> = ({
  field,
  value,
  onChange,
}) => {
  const { t } = useT();
  const id = useId();
  const hintId = `${id}-hint`;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium" lang="en">
        {field.label}
      </label>
      {field.options ? (
        <select id={id} aria-describedby={field.hint ? hintId : undefined} value={value} onChange={(event) => onChange(event.target.value)} className={inputClass}>
          <option value="">{t("signin.choose")}</option>
          {field.options.map((option) => (
            <option key={option} value={option} lang="en">
              {option}
            </option>
          ))}
        </select>
      ) : (
        <input
          id={id}
          aria-describedby={field.hint ? hintId : undefined}
          type={field.type === "phone" ? "tel" : "text"}
          inputMode={field.type === "phone" ? "tel" : undefined}
          autoComplete="off"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          className={inputClass}
        />
      )}
      {field.hint && (
        <p id={hintId} className="text-muted-foreground text-xs leading-snug" lang="en">
          {field.hint}
        </p>
      )}
    </div>
  );
};

/** Step two: the chosen role's setup questions. Every answer is optional. */
const Setup: FC<{ profile: Profile; onBack: () => void }> = ({ profile, onBack }) => {
  const { t } = useT();
  const saved = useProfile((s) => s.fields[profile.id]);
  const choose = useProfile((s) => s.choose);
  const [answers, setAnswers] = useState<ProfileFields>(saved ?? {});

  const submit = (event: FormEvent) => {
    event.preventDefault();
    // A result checked for another role or site expects other bands: start from the Scan page.
    const summary = useAnalysis.getState().summary;
    const site = JSON.stringify(siteAnswers(answers));
    const changed =
      (summary?.profile && summary.profile !== profile.id) ||
      (summary?.setup !== undefined && JSON.stringify(summary.setup) !== site);
    if (changed) void useAnalysis.getState().clear();
    choose(profile.id, answers);
  };

  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <button
        type="button"
        onClick={onBack}
        className="text-muted-foreground hover:text-foreground flex items-center gap-1.5 self-start text-sm"
      >
        <ArrowLeftIcon aria-hidden className="size-4" />
        {t("signin.back")}
      </button>
      <div>
        <h1 className="text-2xl font-medium tracking-tight" lang="en">
          {profile.label}
        </h1>
        <p className="text-muted-foreground mt-1 text-sm">{t("signin.setupIntro")}</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        {profile.setup_fields.map((field) => (
          <Field
            key={field.id}
            field={field}
            value={answers[field.id] ?? ""}
            onChange={(value) => setAnswers((current) => ({ ...current, [field.id]: value }))}
          />
        ))}
      </div>
      <Button type="submit" size="lg" className="self-start px-8">
        {t("signin.start")}
      </Button>
    </form>
  );
};

/** The first screen: "Who's using Argus?". A demo sign-in, kept in this browser. */
export const SignIn: FC = () => {
  const { t, language } = useT();
  const profiles = useProfile((s) => s.profiles);
  const loadError = useProfile((s) => s.loadError);
  const load = useProfile((s) => s.load);
  const [picked, setPicked] = useState<Profile | null>(null);

  useEffect(() => {
    if (!profiles) void load();
  }, [profiles, load]);

  return (
    <div className="relative h-full overflow-y-auto">
      <div className="absolute top-[13px] right-5 z-10">
        <LanguageMenu />
      </div>
      <div className="mx-auto flex min-h-full max-w-3xl flex-col justify-center gap-8 px-4 py-16">
        <p className="text-muted-foreground self-start rounded-full border px-3 py-1 text-xs">{t("signin.demo")}</p>

        {picked ? (
          <Setup profile={picked} onBack={() => setPicked(null)} />
        ) : (
          <div className="flex flex-col gap-6">
            <div>
              <h1 className="text-3xl font-medium tracking-tight">{t("signin.title")}</h1>
              <p className="text-muted-foreground mt-2 max-w-xl">{t("signin.intro")}</p>
            </div>
            {!profiles && !loadError && (
              <p className="text-muted-foreground flex items-center gap-2 text-sm">
                <LoaderIcon aria-hidden className="size-4 animate-spin motion-reduce:animate-none" />
                {t("signin.loading")}
              </p>
            )}
            {loadError && (
              <div role="alert" className="flex flex-wrap items-center gap-3 text-sm">
                <span className="text-rose-400">{t("signin.failed")}</span>
                <Button type="button" variant="outline" size="sm" onClick={() => void load()}>
                  {t("signin.retry")}
                </Button>
              </div>
            )}
            {profiles && (
              <ul className="grid gap-4 sm:grid-cols-2">
                {profiles.map((profile) => {
                  const Icon = ICONS[profile.id] ?? ShieldIcon;
                  return (
                    <li key={profile.id}>
                      <button
                        type="button"
                        onClick={() => setPicked(profile)}
                        className={cn(
                          "bg-muted/40 hover:bg-muted/70 hover:border-foreground/30 focus-visible:ring-ring/50 flex h-full min-h-44 w-full flex-col gap-3 rounded-2xl border p-6 text-start transition-colors outline-none focus-visible:ring-2 motion-reduce:transition-none",
                        )}
                      >
                        <Icon aria-hidden className="text-muted-foreground size-8" strokeWidth={1.5} />
                        <span className="text-xl font-medium tracking-tight" lang="en">
                          {profile.label}
                        </span>
                        <span className="text-muted-foreground text-sm" lang="en">
                          {profile.who}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
            {profiles && language !== "en" && (
              <p className="text-muted-foreground text-xs italic">{t("report.detailsInEnglish")}</p>
            )}
          </div>
        )}

        <p className="text-muted-foreground text-xs">{t("signin.saved")}</p>
      </div>
    </div>
  );
};

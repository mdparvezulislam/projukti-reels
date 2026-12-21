"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  Clock,
  Globe,
  Play,
  Plus,
  ShoppingBag,
  Trash2,
} from "lucide-react";
import {
  apiFetch,
  getApiBase,
  type AutopilotRuleItem,
  type DestinationItem,
  type HealthInfo,
  type ProductItem,
} from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";

export default function CommercePage() {
  const [products, setProducts] = useState<ProductItem[]>([]);
  const [destinations, setDestinations] = useState<DestinationItem[]>([]);
  const [rules, setRules] = useState<AutopilotRuleItem[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  // Product form
  const [pName, setPName] = useState("");
  const [pCategory, setPCategory] = useState("Tech & Gadgets");
  const [pRegPrice, setPRegPrice] = useState("");
  const [pOfferPrice, setPOfferPrice] = useState("");
  const [pBenefits, setPBenefits] = useState("");
  const [pKeyword, setPKeyword] = useState("DAM");
  const [pOrderUrl, setPOrderUrl] = useState("");
  const [pBrand, setPBrand] = useState("");
  const [pFile, setPFile] = useState<File | null>(null);
  const [pImportUrl, setPImportUrl] = useState("");
  const [shopUrlHint, setShopUrlHint] = useState("");

  // Destination form
  const [dType, setDType] = useState<"facebook_page" | "facebook_group" | "youtube_channel">("facebook_page");
  const [dName, setDName] = useState("");
  const [dExternalId, setDExternalId] = useState("");
  const [dUrl, setDUrl] = useState("");
  const [dToken, setDToken] = useState("");
  const [dNiche, setDNiche] = useState("ecommerce");
  const [dLang, setDLang] = useState<"bn" | "en">("bn");
  const [dLimit, setDLimit] = useState(5);
  const [dHashtags, setDHashtags] = useState("#Reels #Bangladesh #Offer #Gadget");
  const [dCta, setDCta] = useState("");

  // Autopilot form
  const [rName, setRName] = useState("Daily Peak E-Commerce Reels");
  const [rDestIds, setRDestIds] = useState<number[]>([]);
  const [rSlots, setRSlots] = useState("09:30,13:00,18:30,21:30");
  const [rJitter, setRJitter] = useState(10);
  const [rCooldown, setRCooldown] = useState(3);
  const [rLang, setRLang] = useState<"any" | "bn" | "en">("any");
  const [rFirstComment, setRFirstComment] = useState(true);

  // 1-Click Social Connect state
  const [fbAppId, setFbAppId] = useState("");
  const [fbAppSecret, setFbAppSecret] = useState("");
  const [fbShortToken, setFbShortToken] = useState("");

  const loadAll = useCallback(async () => {
    try {
      const [p, d, r] = await Promise.all([
        apiFetch<ProductItem[]>("/api/products"),
        apiFetch<DestinationItem[]>("/api/destinations"),
        apiFetch<AutopilotRuleItem[]>("/api/autopilot"),
      ]);
      setProducts(p);
      setDestinations(d);
      setRules(r);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load commerce data");
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiFetch<ProductItem[]>("/api/products"),
      apiFetch<DestinationItem[]>("/api/destinations"),
      apiFetch<AutopilotRuleItem[]>("/api/autopilot"),
      apiFetch<HealthInfo>("/api/health").catch(() => null),
    ])
      .then(([p, d, r, health]) => {
        if (!active) return;
        setProducts(p);
        setDestinations(d);
        setRules(r);
        if (health?.defaults) {
          if (health.defaults.default_cta_keyword) setPKeyword(health.defaults.default_cta_keyword);
          if (health.defaults.language) setDLang(health.defaults.language);
          if (health.defaults.default_hashtags) setDHashtags(health.defaults.default_hashtags);
          if (health.defaults.shop_url) setShopUrlHint(health.defaults.shop_url);
        }
        setError("");
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load commerce data");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleImportProductUrl() {
    if (!pImportUrl.trim()) return;
    setBusy("import-url");
    setError("");
    try {
      const info = await apiFetch<{
        name: string;
        brand_name: string;
        order_url: string;
        offer_price: string;
        benefits: string[];
      }>("/api/products/from-url", {
        method: "POST",
        body: JSON.stringify({ url: pImportUrl.trim() }),
      });
      if (!pName && info.name) setPName(info.name);
      if (info.brand_name) setPBrand(info.brand_name);
      if (info.order_url) setPOrderUrl(info.order_url);
      if (info.offer_price) setPOfferPrice(info.offer_price);
      if (!pBenefits && info.benefits?.length) setPBenefits(info.benefits.join("\n"));
      setNotice(`Imported store details from ${info.brand_name || info.order_url}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to import URL");
    } finally {
      setBusy(null);
    }
  }

  async function handleCreateProduct(e: React.FormEvent) {
    e.preventDefault();
    setBusy("product");
    setNotice("");
    setError("");
    try {
      const created = await apiFetch<ProductItem>("/api/products", {
        method: "POST",
        body: JSON.stringify({
          name: pName,
          category: pCategory,
          regular_price: pRegPrice,
          offer_price: pOfferPrice,
          currency: "BDT",
          benefits: pBenefits
            .split("\n")
            .map((x) => x.trim())
            .filter(Boolean)
            .slice(0, 5),
          cta_keyword: pKeyword,
          order_url: pOrderUrl,
          brand_name: pBrand,
        }),
      });
      if (pFile && created.id) {
        const fd = new FormData();
        fd.append("file", pFile);
        const res = await fetch(
          `${getApiBase()}/api/products/${created.id}/image`,
          { method: "POST", body: fd }
        );
        if (!res.ok) {
          throw new Error("Product saved, but image upload failed.");
        }
      }
      setPName("");
      setPRegPrice("");
      setPOfferPrice("");
      setPBenefits("");
      setPOrderUrl("");
      setPFile(null);
      setNotice(`Added product "${created.name}".`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save product");
    } finally {
      setBusy(null);
    }
  }

  async function handleDeleteProduct(id: number) {
    setBusy(`del-p-${id}`);
    try {
      await apiFetch(`/api/products/${id}`, { method: "DELETE" });
      setNotice(`Deleted product #${id}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleCreateDestination(e: React.FormEvent) {
    e.preventDefault();
    setBusy("dest");
    setNotice("");
    setError("");
    try {
      const created = await apiFetch<DestinationItem>("/api/destinations", {
        method: "POST",
        body: JSON.stringify({
          dest_type: dType,
          name: dName,
          external_id: dExternalId,
          url: dUrl,
          access_token: dToken,
          niche: dNiche,
          language: dLang,
          daily_limit: Number(dLimit),
          default_hashtags: dHashtags,
          default_cta: dCta,
          enabled: true,
        }),
      });
      setDName("");
      setDExternalId("");
      setDUrl("");
      setDToken("");
      setDCta("");
      setNotice(`Added destination "${created.name}".`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save destination");
    } finally {
      setBusy(null);
    }
  }

  async function handleTestDestination(id: number) {
    setBusy(`test-${id}`);
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ ok: boolean; note?: string; page?: { name?: string } }>(
        `/api/destinations/${id}/test`,
        { method: "POST" }
      );
      setNotice(res.note || `Verified Facebook Page: ${res.page?.name || "OK"}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleDeleteDestination(id: number) {
    setBusy(`del-d-${id}`);
    try {
      await apiFetch(`/api/destinations/${id}`, { method: "DELETE" });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleCreateRule(e: React.FormEvent) {
    e.preventDefault();
    if (rDestIds.length === 0) {
      setError("Select at least one Facebook Page or YouTube destination for Auto-Pilot.");
      return;
    }
    setBusy("rule");
    setNotice("");
    setError("");
    try {
      const created = await apiFetch<AutopilotRuleItem>("/api/autopilot", {
        method: "POST",
        body: JSON.stringify({
          name: rName,
          destination_ids: rDestIds,
          slots_csv: rSlots,
          jitter_minutes: Number(rJitter),
          cooldown_days: Number(rCooldown),
          language: rLang,
          auto_first_comment: rFirstComment,
          enabled: true,
        }),
      });
      setNotice(`Created Auto-Pilot schedule "${created.name}".`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create schedule");
    } finally {
      setBusy(null);
    }
  }

  async function handleRunRuleNow(id: number) {
    setBusy(`run-${id}`);
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ published: number; reason?: string }>(
        `/api/autopilot/${id}/run-now`,
        { method: "POST" }
      );
      setNotice(
        res.reason || `Auto-Pilot rule #${id} processed ${res.published} destination publication(s).`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Auto-Pilot run failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleToggleRule(id: number, enabled: boolean) {
    setBusy(`tog-${id}`);
    try {
      await apiFetch(`/api/autopilot/${id}/toggle?enabled=${enabled}`, { method: "PATCH" });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Toggle failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleDeleteRule(id: number) {
    setBusy(`del-r-${id}`);
    try {
      await apiFetch(`/api/autopilot/${id}`, { method: "DELETE" });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleConnectYouTube() {
    setBusy("yt-oauth");
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ auth_url: string }>("/api/auth/youtube/start");
      window.location.href = res.auth_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "YouTube OAuth failed");
      setBusy(null);
    }
  }

  async function handleExchangeFacebook(e: React.FormEvent) {
    e.preventDefault();
    setBusy("fb-exchange");
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ pages_connected: number; pages: { name: string }[] }>(
        "/api/auth/facebook/exchange-token",
        {
          method: "POST",
          body: JSON.stringify({
            app_id: fbAppId.trim(),
            app_secret: fbAppSecret.trim(),
            short_token: fbShortToken.trim(),
          }),
        }
      );
      setFbShortToken("");
      setNotice(
        `Connected ${res.pages_connected} Facebook Page(s) with never-expiring tokens: ${res.pages.map((p) => p.name).join(", ")}`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Facebook token exchange failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleSetupDaily5() {
    setBusy("setup-daily-5");
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{
        daily_target: number;
        interval_hours: number;
        slots_csv: string;
        destination_ids: number[];
      }>("/api/automation/setup-daily-5", {
        method: "POST",
        body: JSON.stringify({ daily_target: 5 }),
      });
      setNotice(
        `Daily ${res.daily_target}x Auto-Generate (every ${res.interval_hours}h) & Auto-Post (${res.slots_csv}) enabled for ${res.destination_ids.length} destination(s).`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Daily 5x setup failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleSetupShop() {
    setBusy("set-shop");
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ shop_name: string; shop_url: string; default_hashtags: string }>(
        "/api/commerce/setup-shop",
        { method: "POST" }
      );
      setNotice(`Configured ${res.shop_name} (${res.shop_url}) defaults & Official Page slot.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Shop setup failed");
    } finally {
      setBusy(null);
    }
  }

  const pageDestinations = destinations.filter((d) => d.dest_type !== "facebook_group");

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-foreground">
            Commerce
          </h1>
          <p className="text-xs text-muted-foreground">
            Products, social destinations &amp; automated daily schedule
          </p>
        </div>

        <Button
          type="button"
          variant="outline"
          disabled={busy !== null}
          onClick={handleSetupShop}
          className="min-h-[40px] border-primary/40 bg-[var(--primary-soft)] text-xs font-medium text-primary hover:bg-[var(--primary-soft)]"
        >
          <ShoppingBag className="mr-1.5 h-3.5 w-3.5" />
          Setup Shop Defaults
        </Button>
      </div>

      {notice && (
        <div role="status" className="rounded-md border border-[var(--status-ok)]/40 bg-[var(--status-ok-bg)] px-4 py-2.5 text-sm text-[var(--status-ok-text)]">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-md border border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] px-4 py-2.5 text-sm text-[var(--status-danger-text)]">
          {error}
        </div>
      )}

      <Tabs defaultValue="products" className="space-y-4">
        <TabsList className="h-auto w-full flex-wrap justify-start gap-1 border border-border bg-card p-1 sm:w-fit">
          <TabsTrigger value="products">Products ({products.length})</TabsTrigger>
          <TabsTrigger value="destinations">Pages &amp; Groups ({destinations.length})</TabsTrigger>
          <TabsTrigger value="autopilot">Daily Auto-Pilot ({rules.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="products" className="space-y-5">
          <form
            onSubmit={handleCreateProduct}
            className="space-y-4 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-5"
          >
            <div className="flex items-center gap-2 text-base font-semibold text-foreground">
              <ShoppingBag className="h-4 w-4 text-primary" />
              Add E-Commerce Product Offer
            </div>
            <div className="flex flex-col gap-2 rounded border border-border bg-background p-3 sm:flex-row sm:items-end">
              <div className="flex-1 space-y-1">
                <Label htmlFor="prod-import-url">Auto-Fill from Store or Product URL (Optional)</Label>
                <Input
                  id="prod-import-url"
                  placeholder={shopUrlHint ? `${shopUrlHint} or product URL` : "https://yourstore.example/ or product URL"}
                  value={pImportUrl}
                  onChange={(e) => setPImportUrl(e.target.value)}
                  className="h-10 bg-card border-border"
                />
              </div>
              <Button
                type="button"
                variant="outline"
                disabled={busy !== null || !pImportUrl.trim()}
                onClick={handleImportProductUrl}
                className="h-10 border-primary/40 bg-[var(--primary-soft)] text-xs text-primary"
              >
                {busy === "import-url" ? "Fetching…" : "Fetch Store Info"}
              </Button>
            </div>
            <div className="grid gap-4 md:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor="prod-name">Product Name</Label>
                <Input
                  id="prod-name"
                  required
                  placeholder="e.g., Mini Portable Blender Pro"
                  value={pName}
                  onChange={(e) => setPName(e.target.value)}
                  className="h-11 bg-background border-border"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="prod-brand">Brand / Store Badge</Label>
                <Input
                  id="prod-brand"
                  placeholder="e.g., Projukti Mart"
                  value={pBrand}
                  onChange={(e) => setPBrand(e.target.value)}
                  className="h-11 bg-background border-border"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="prod-cat">Category</Label>
                <Input
                  id="prod-cat"
                  value={pCategory}
                  onChange={(e) => setPCategory(e.target.value)}
                  className="h-11 bg-background border-border"
                />
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="space-y-1.5">
                <Label htmlFor="prod-reg">Regular Price (BDT)</Label>
                <Input
                  id="prod-reg"
                  placeholder="1490"
                  value={pRegPrice}
                  onChange={(e) => setPRegPrice(e.target.value)}
                  className="h-11 bg-background border-border font-mono tabular-nums"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="prod-offer">Offer Price (BDT)</Label>
                <Input
                  id="prod-offer"
                  placeholder="890"
                  value={pOfferPrice}
                  onChange={(e) => setPOfferPrice(e.target.value)}
                  className="h-11 bg-background border-border font-mono tabular-nums"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="prod-kw">Comment CTA Keyword</Label>
                <Input
                  id="prod-kw"
                  placeholder="DAM"
                  value={pKeyword}
                  onChange={(e) => setPKeyword(e.target.value)}
                  className="h-11 bg-background border-border font-mono"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="prod-img">Product Photo (Optional)</Label>
                <Input
                  id="prod-img"
                  type="file"
                  accept="image/*"
                  onChange={(e) => setPFile(e.target.files?.[0] || null)}
                  className="h-11 bg-background border-border pt-2 text-xs"
                />
              </div>
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="prod-benefits">3 Key Benefits (one per line)</Label>
                <Textarea
                  id="prod-benefits"
                  rows={3}
                  placeholder={"USB Type-C Rechargeable\n6 Stainless Blades\nCash on Delivery All Bangladesh"}
                  value={pBenefits}
                  onChange={(e) => setPBenefits(e.target.value)}
                  className="bg-background border-border"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="prod-url">Order / WhatsApp / Messenger Link (Posted in First Comment)</Label>
                <Input
                  id="prod-url"
                  placeholder="https://m.me/yourpage or https://wa.me/8801..."
                  value={pOrderUrl}
                  onChange={(e) => setPOrderUrl(e.target.value)}
                  className="h-11 bg-background border-border"
                />
              </div>
            </div>

            <Button
              type="submit"
              disabled={busy !== null}
              className="min-h-[44px] bg-primary font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
            >
              <Plus className="mr-2 h-4 w-4" />
              Save Product Offer
            </Button>
          </form>

          <div className="grid gap-3 md:grid-cols-2">
            {products.map((p) => (
              <div
                key={p.id}
                className="flex items-start justify-between gap-3 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-4"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-foreground">{p.name}</span>
                    {p.offer_price && (
                      <Badge variant="outline" className="border-[var(--status-ok)]/40 font-mono text-[var(--status-ok-text)]">
                        {p.offer_price} {p.currency}
                      </Badge>
                    )}
                    <Badge variant="outline" className="border-[var(--border-strong)] font-mono text-[11px] text-primary">
                      CTA: {p.cta_keyword}
                    </Badge>
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {p.benefits?.join(" • ") || p.category}
                  </div>
                  {p.order_url && (
                    <div className="font-mono text-[11px] text-muted-foreground truncate max-w-sm">
                      {p.order_url}
                    </div>
                  )}
                </div>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => handleDeleteProduct(p.id)}
                  aria-label={`Delete product ${p.id}`}
                  className="min-h-[44px] border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] px-3 text-[var(--status-danger-text)]"
                >
                  <Trash2 className="h-4 w-4" />
                </Button>
              </div>
            ))}
          </div>
        </TabsContent>

        <TabsContent value="destinations" className="space-y-5">
          <div className="rounded-md border border-[var(--status-warn)]/40 bg-[var(--status-warn-bg)] px-4 py-3 text-xs text-[var(--status-warn-text)]">
            <strong>Meta Graph API v27.0 Note:</strong> Direct auto-publishing works for <strong>Facebook Pages</strong> (up to 30 Reels/day per Page) + auto First-Comment links. Meta permanently removed the Groups API in 2024, so <strong>Facebook Groups</strong> added here automatically receive unique anti-spam spun captions in the <strong>Group Share Kit Queue</strong> on the Publish page.
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div className="space-y-3 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-5">
              <div className="text-base font-semibold text-foreground">
                YouTube Shorts — 1-Click Localhost OAuth
              </div>
              <p className="text-xs text-muted-foreground">
                Connects your Google Channel using <code className="text-foreground/85">client_secret.json</code> (configured in Settings) and saves a persistent Refresh Token + Channel destination automatically.
              </p>
              <Button
                type="button"
                onClick={handleConnectYouTube}
                disabled={busy === "yt-oauth"}
                className="min-h-[44px] bg-primary text-primary-foreground font-semibold hover:bg-[var(--primary-hover)]"
              >
                {busy === "yt-oauth" ? "Opening Google OAuth..." : "Connect YouTube (1-Click OAuth)"}
              </Button>
            </div>

            <form
              onSubmit={handleExchangeFacebook}
              className="space-y-3 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-5"
            >
              <div className="text-base font-semibold text-foreground">
                Facebook Pages — Never-Expiring Token Exchange
              </div>
              <p className="text-xs text-muted-foreground">
                Paste your Meta App ID, App Secret &amp; short-lived User Token (or leave App ID/Secret blank for a Business System User Token) to auto-connect all your Pages.
              </p>
              <div className="grid gap-2 sm:grid-cols-2">
                <Input
                  placeholder="Meta App ID (optional for System User)"
                  value={fbAppId}
                  onChange={(e) => setFbAppId(e.target.value)}
                  className="h-10 bg-background border-border text-xs"
                />
                <Input
                  type="password"
                  placeholder="Meta App Secret"
                  value={fbAppSecret}
                  onChange={(e) => setFbAppSecret(e.target.value)}
                  className="h-10 bg-background border-border text-xs"
                />
              </div>
              <div className="flex gap-2">
                <Input
                  type="password"
                  required
                  placeholder="Paste User Token / System User Token..."
                  value={fbShortToken}
                  onChange={(e) => setFbShortToken(e.target.value)}
                  className="h-10 bg-background border-border text-xs"
                />
                <Button
                  type="submit"
                  disabled={busy === "fb-exchange"}
                  className="min-h-[40px] shrink-0 bg-primary text-primary-foreground font-semibold hover:bg-[var(--primary-hover)]"
                >
                  {busy === "fb-exchange" ? "Connecting..." : "Connect Pages"}
                </Button>
              </div>
            </form>
          </div>

          <form
            onSubmit={handleCreateDestination}
            className="space-y-4 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-5"
          >
            <div className="flex items-center gap-2 text-base font-semibold text-foreground">
              <Globe className="h-4 w-4 text-primary" />
              Add Facebook Page or Group Target
            </div>

            <div className="grid gap-4 md:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor="dest-type">Destination Type</Label>
                <select
                  id="dest-type"
                  value={dType}
                  onChange={(e) =>
                    setDType(
                      e.target.value as "facebook_page" | "facebook_group" | "youtube_channel"
                    )
                  }
                  className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
                >
                  <option value="facebook_page">Facebook Page (Direct API Reels)</option>
                  <option value="facebook_group">Facebook Group (Share Kit Queue)</option>
                  <option value="youtube_channel">YouTube Shorts Channel</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="dest-name">Display Name</Label>
                <Input
                  id="dest-name"
                  required
                  placeholder="e.g., Gadget BD Store / BD Gadget Deals Group"
                  value={dName}
                  onChange={(e) => setDName(e.target.value)}
                  className="h-11 bg-background border-border"
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="dest-niche">Niche / Language</Label>
                <div className="grid grid-cols-2 gap-2">
                  <Input
                    id="dest-niche"
                    value={dNiche}
                    onChange={(e) => setDNiche(e.target.value)}
                    className="h-11 bg-background border-border"
                  />
                  <select
                    aria-label="Destination language"
                    value={dLang}
                    onChange={(e) => setDLang(e.target.value === "en" ? "en" : "bn")}
                    className="h-11 rounded-md border border-border bg-background px-2 text-sm text-foreground"
                  >
                    <option value="bn">BN</option>
                    <option value="en">EN</option>
                  </select>
                </div>
              </div>
            </div>

            <div className="grid gap-4 md:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor="dest-ext">
                  {dType === "facebook_page" ? "Facebook Page ID" : "Group / Channel URL or ID"}
                </Label>
                <Input
                  id="dest-ext"
                  placeholder={dType === "facebook_page" ? "10459..." : "Optional ID"}
                  value={dExternalId}
                  onChange={(e) => setDExternalId(e.target.value)}
                  className="h-11 bg-background border-border font-mono"
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="dest-url">Page or Group URL</Label>
                <Input
                  id="dest-url"
                  placeholder="https://www.facebook.com/groups/..."
                  value={dUrl}
                  onChange={(e) => setDUrl(e.target.value)}
                  className="h-11 bg-background border-border"
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="dest-limit">Daily Post Cap (max 30)</Label>
                <Input
                  id="dest-limit"
                  type="number"
                  min={1}
                  max={30}
                  value={dLimit}
                  onChange={(e) => setDLimit(Number(e.target.value))}
                  className="h-11 bg-background border-border font-mono tabular-nums"
                />
              </div>
            </div>

            {dType === "facebook_page" && (
              <div className="space-y-1.5">
                <Label htmlFor="dest-token">Page Access Token (Masked after save)</Label>
                <Input
                  id="dest-token"
                  type="password"
                  placeholder="EAAG..."
                  value={dToken}
                  onChange={(e) => setDToken(e.target.value)}
                  className="h-11 bg-background border-border font-mono"
                />
              </div>
            )}

            <div className="grid gap-4 md:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="dest-tags">Default Hashtags</Label>
                <Input
                  id="dest-tags"
                  value={dHashtags}
                  onChange={(e) => setDHashtags(e.target.value)}
                  className="h-11 bg-background border-border"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="dest-cta">Default Closing CTA Line (Optional)</Label>
                <Input
                  id="dest-cta"
                  placeholder="Inbox করুন অথবা কমেন্টে DAM লিখুন!"
                  value={dCta}
                  onChange={(e) => setDCta(e.target.value)}
                  className="h-11 bg-background border-border"
                />
              </div>
            </div>

            <Button
              type="submit"
              disabled={busy !== null}
              className="min-h-[44px] bg-primary font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
            >
              <Plus className="mr-2 h-4 w-4" />
              Add Destination
            </Button>
          </form>

          <div className="divide-y divide-border rounded-xl shadow-xs-xl shadow-xs border border-border bg-card">
            {destinations.length === 0 ? (
              <div className="p-8 text-center text-sm text-muted-foreground">
                No destinations configured yet. Add your Facebook Pages and Groups above.
              </div>
            ) : (
              destinations.map((d) => (
                <div
                  key={d.id}
                  className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="outline" className="border-[var(--border-strong)] font-mono text-[11px] uppercase text-primary">
                        {d.dest_type.replace("_", " ")}
                      </Badge>
                      <span className="font-semibold text-foreground">{d.name}</span>
                      <span className="font-mono text-xs text-muted-foreground">
                        Cap {d.daily_limit}/day
                      </span>
                    </div>
                    <div className="font-mono text-xs text-muted-foreground">
                      {d.external_id || d.url || "No ID/URL"} {d.has_token ? "• Token Saved" : ""}
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => handleTestDestination(d.id)}
                      className="min-h-[44px] border-[var(--border-strong)] bg-secondary text-xs text-foreground"
                    >
                      <CheckCircle2 className="mr-1.5 h-3.5 w-3.5 text-[var(--status-ok-text)]" />
                      Verify
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => handleDeleteDestination(d.id)}
                      aria-label={`Delete destination ${d.id}`}
                      className="min-h-[44px] border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] px-3 text-[var(--status-danger-text)]"
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </div>
                </div>
              ))
            )}
          </div>
        </TabsContent>

        <TabsContent value="autopilot" className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-md border border-primary/40 bg-[var(--primary-soft)] p-5">
            <div className="space-y-1">
              <div className="text-base font-semibold text-foreground">
                Daily 5x Auto-Generate + Auto-Post (Facebook &amp; YouTube)
              </div>
              <p className="text-xs text-foreground/85">
                Automatically generates up to 5 Reels/day (every 4.5h) and posts across all enabled Facebook Pages &amp; YouTube Channels at 09:30, 13:00, 16:30, 19:30, and 22:00 (with 15m jitter).
              </p>
            </div>
            <Button
              type="button"
              onClick={handleSetupDaily5}
              disabled={busy === "setup-daily-5"}
              className="min-h-[44px] bg-primary text-primary-foreground font-semibold hover:bg-[var(--primary-hover)]"
            >
              {busy === "setup-daily-5" ? "Activating..." : "Enable Daily 5x Automation"}
            </Button>
          </div>

          <form
            onSubmit={handleCreateRule}
            className="space-y-4 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-5"
          >
            <div className="flex items-center gap-2 text-base font-semibold text-foreground">
              <Clock className="h-4 w-4 text-primary" />
              Daily All-Time Auto-Pilot Schedule
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="rule-name">Schedule Name</Label>
                <Input
                  id="rule-name"
                  required
                  value={rName}
                  onChange={(e) => setRName(e.target.value)}
                  className="h-11 bg-background border-border"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rule-slots">Daily Time Slots (HH:MM Asia/Dhaka, comma-separated)</Label>
                <Input
                  id="rule-slots"
                  required
                  value={rSlots}
                  onChange={(e) => setRSlots(e.target.value)}
                  className="h-11 bg-background border-border font-mono"
                />
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor="rule-jitter">Organic Jitter (± minutes)</Label>
                <Input
                  id="rule-jitter"
                  type="number"
                  min={0}
                  max={45}
                  value={rJitter}
                  onChange={(e) => setRJitter(Number(e.target.value))}
                  className="h-11 bg-background border-border font-mono tabular-nums"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rule-cool">Repeat Cooldown (Days)</Label>
                <Input
                  id="rule-cool"
                  type="number"
                  min={0}
                  max={30}
                  value={rCooldown}
                  onChange={(e) => setRCooldown(Number(e.target.value))}
                  className="h-11 bg-background border-border font-mono tabular-nums"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rule-lang">Reel Language Filter</Label>
                <select
                  id="rule-lang"
                  value={rLang}
                  onChange={(e) => setRLang(e.target.value as "any" | "bn" | "en")}
                  className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
                >
                  <option value="any">Any Language</option>
                  <option value="bn">Bangla Only</option>
                  <option value="en">English Only</option>
                </select>
              </div>
            </div>

            <fieldset className="space-y-2 rounded border border-border bg-background p-3">
              <legend className="px-1 text-xs font-medium text-muted-foreground">
                Target Pages / Channels for Auto-Rotation
              </legend>
              {pageDestinations.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  Add at least one Facebook Page or YouTube Channel in the Pages &amp; Groups tab first.
                </p>
              ) : (
                <div className="flex flex-wrap gap-4 pt-1">
                  {pageDestinations.map((d) => {
                    const checked = rDestIds.includes(d.id);
                    return (
                      <label key={d.id} className="inline-flex min-h-[36px] items-center gap-2 text-sm cursor-pointer">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) =>
                            setRDestIds((prev) =>
                              e.target.checked
                                ? [...prev, d.id]
                                : prev.filter((x) => x !== d.id)
                            )
                          }
                          className="h-4 w-4 accent-primary"
                        />
                        {d.name}
                      </label>
                    );
                  })}
                </div>
              )}
            </fieldset>

            <label className="inline-flex min-h-[36px] items-center gap-2 text-sm text-foreground/85 cursor-pointer">
              <input
                type="checkbox"
                checked={rFirstComment}
                onChange={(e) => setRFirstComment(e.target.checked)}
                className="h-4 w-4 accent-primary"
              />
              Auto-Post Product Link &amp; Price in First Comment (keeps captions link-free for higher reach)
            </label>

            <div>
              <Button
                type="submit"
                disabled={busy !== null}
                className="min-h-[44px] bg-primary font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
              >
                <Plus className="mr-2 h-4 w-4" />
                Save Auto-Pilot Rule
              </Button>
            </div>
          </form>

          <div className="divide-y divide-border rounded-xl shadow-xs-xl shadow-xs border border-border bg-card">
            {rules.map((r) => (
              <div
                key={r.id}
                className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-foreground">{r.name}</span>
                    <Badge
                      variant="outline"
                      className={`font-mono text-[11px] uppercase ${
                        r.enabled ? "border-[var(--status-ok)]/40 text-[var(--status-ok-text)]" : "border-border text-muted-foreground"
                      }`}
                    >
                      {r.enabled ? "ACTIVE" : "PAUSED"}
                    </Badge>
                  </div>
                  <div className="font-mono text-xs text-muted-foreground">
                    Slots: {r.slots_csv} (±{r.jitter_minutes}m) • {r.destination_ids.length} Page(s) • Cooldown {r.cooldown_days}d
                  </div>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => handleRunRuleNow(r.id)}
                    className="min-h-[44px] border-primary/40 bg-[var(--primary-soft)] text-xs text-primary"
                  >
                    <Play className="mr-1.5 h-3.5 w-3.5" />
                    Run Slot Now
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => handleToggleRule(r.id, !r.enabled)}
                    className="min-h-[44px] border-[var(--border-strong)] bg-secondary text-xs text-foreground"
                  >
                    {r.enabled ? "Pause" : "Resume"}
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => handleDeleteRule(r.id)}
                    aria-label={`Delete autopilot rule ${r.id}`}
                    className="min-h-[44px] border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] px-3 text-[var(--status-danger-text)]"
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}

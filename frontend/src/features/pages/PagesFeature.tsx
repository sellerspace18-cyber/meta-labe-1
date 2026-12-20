"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { CopyButton, EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import {
  fetchPageComments,
  fetchPageInsights,
  fetchPagePosts,
  fetchPages,
  publishPagePost,
  replyToComment,
  syncPages,
} from "./api";
import styles from "./PagesFeature.module.css";
import type {
  MetaPage,
  PageComment,
  PageInsight,
  PagePost,
} from "./types";

type WorkspaceTab = "posts" | "comments" | "insights";

function displayValue(value: string | number | null | undefined) {
  return value === null || value === undefined || value === "" ? "—" : String(value);
}

function formatDate(value: string | null | undefined) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function formatInsightValue(value: unknown) {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return JSON.stringify(value);
}

function errorMessage(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

function isPageTokenError(error: unknown) {
  if (!(error instanceof Error)) return false;
  return error.message.toLowerCase().includes("pages access token")
    || error.message.toLowerCase().includes("meta_page_token");
}

export function PagesFeature() {
  const [pages, setPages] = useState<MetaPage[]>([]);
  const [pagesLoading, setPagesLoading] = useState(true);
  const [pagesError, setPagesError] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [syncConfirmation, setSyncConfirmation] = useState(false);
  const [syncError, setSyncError] = useState("");
  const [tokenMissing, setTokenMissing] = useState(false);
  const [notice, setNotice] = useState("");
  const [selectedPage, setSelectedPage] = useState<MetaPage | null>(null);
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("posts");
  const [posts, setPosts] = useState<PagePost[]>([]);
  const [comments, setComments] = useState<PageComment[]>([]);
  const [insights, setInsights] = useState<PageInsight[]>([]);
  const [workspaceLoading, setWorkspaceLoading] = useState(false);
  const [workspaceError, setWorkspaceError] = useState("");
  const [publishText, setPublishText] = useState("");
  const [pendingPost, setPendingPost] = useState("");
  const [publishing, setPublishing] = useState(false);
  const [publishError, setPublishError] = useState("");
  const [replyTexts, setReplyTexts] = useState<Record<string, string>>({});
  const [pendingReply, setPendingReply] = useState<{ commentId: string; message: string } | null>(null);
  const [replying, setReplying] = useState(false);
  const [replyError, setReplyError] = useState("");
  const workspaceRequest = useRef(0);

  useEffect(() => {
    let active = true;
    fetchPages()
      .then((rows) => {
        if (active) setPages(rows);
      })
      .catch((error: unknown) => {
        if (active) setPagesError(errorMessage(error, "Stored Meta Pages could not be loaded."));
      })
      .finally(() => {
        if (active) setPagesLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function loadWorkspace(pageId: string) {
    const requestId = ++workspaceRequest.current;
    setWorkspaceLoading(true);
    setWorkspaceError("");
    const results = await Promise.allSettled([
      fetchPagePosts(pageId),
      fetchPageComments(pageId),
      fetchPageInsights(pageId),
    ]);
    if (requestId !== workspaceRequest.current) return;

    const [postResult, commentResult, insightResult] = results;
    if (postResult.status === "fulfilled") setPosts(postResult.value);
    if (commentResult.status === "fulfilled") setComments(commentResult.value);
    if (insightResult.status === "fulfilled") setInsights(insightResult.value);
    const errors = results.flatMap((result) =>
      result.status === "rejected" ? [errorMessage(result.reason, "Stored page data could not be loaded.")] : [],
    );
    setWorkspaceError(errors.join(" "));
    setWorkspaceLoading(false);
  }

  function selectPage(page: MetaPage) {
    setSelectedPage(page);
    setActiveTab("posts");
    setPosts([]);
    setComments([]);
    setInsights([]);
    setPublishText("");
    setPendingPost("");
    setPendingReply(null);
    setReplyTexts({});
    void loadWorkspace(page.page_id);
  }

  async function confirmSync() {
    setSyncing(true);
    setSyncError("");
    setNotice("");
    setTokenMissing(false);
    try {
      const result = await syncPages();
      setNotice(`${result.message} (${result.pages_synced} pages, ${result.posts_synced} posts, ${result.comments_synced} comments, ${result.insights_synced} insights.)`);
      setSyncConfirmation(false);
      try {
        const rows = await fetchPages();
        setPages(rows);
        setPagesError("");
        const currentPage = selectedPage && rows.find((page) => page.page_id === selectedPage.page_id);
        setSelectedPage(currentPage ?? null);
        if (currentPage) void loadWorkspace(currentPage.page_id);
      } catch (error) {
        setPagesError(errorMessage(error, "Synced Pages could not be reloaded."));
      }
    } catch (error) {
      setSyncError(errorMessage(error, "Meta Pages sync failed."));
      setTokenMissing(isPageTokenError(error));
    } finally {
      setSyncing(false);
    }
  }

  function preparePost(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPublishError("");
    setPendingPost(publishText.trim());
  }

  async function confirmPublish() {
    if (!selectedPage || !pendingPost) return;
    setPublishing(true);
    setPublishError("");
    setNotice("");
    try {
      await publishPagePost(selectedPage.page_id, { message: pendingPost });
      setPendingPost("");
      setPublishText("");
      setNotice("Page post published successfully.");
      try {
        const rows = await fetchPagePosts(selectedPage.page_id);
        setPosts(rows);
      } catch (error) {
        setWorkspaceError(errorMessage(error, "The published post succeeded, but stored posts could not be reloaded."));
      }
    } catch (error) {
      setPublishError(errorMessage(error, "The page post could not be published."));
    } finally {
      setPublishing(false);
    }
  }

  function prepareReply(event: FormEvent<HTMLFormElement>, commentId: string) {
    event.preventDefault();
    setReplyError("");
    const message = (replyTexts[commentId] ?? "").trim();
    if (message) setPendingReply({ commentId, message });
  }

  async function confirmReply() {
    if (!pendingReply || !selectedPage) return;
    setReplying(true);
    setReplyError("");
    setNotice("");
    try {
      await replyToComment(pendingReply.commentId, { message: pendingReply.message });
      setReplyTexts((previous) => ({ ...previous, [pendingReply.commentId]: "" }));
      setPendingReply(null);
      setNotice("Comment reply sent successfully.");
      try {
        const rows = await fetchPageComments(selectedPage.page_id);
        setComments(rows);
      } catch (error) {
        setWorkspaceError(errorMessage(error, "The reply succeeded, but stored comments could not be reloaded."));
      }
    } catch (error) {
      setReplyError(errorMessage(error, "The comment reply could not be sent."));
    } finally {
      setReplying(false);
    }
  }

  return (
    <>
      <div className={styles.headerRow}>
        <PageHeading
          eyebrow="META PAGES WORKSPACE"
          title="Pages"
          description="Review Facebook and linked Instagram data stored in MySQL. Syncing, publishing, and replying happen only after confirmation."
        />
        <div className={styles.headerActions}>
          <button
            className="button button-primary"
            type="button"
            onClick={() => {
              setSyncError("");
              setNotice("");
              setSyncConfirmation(true);
            }}
            disabled={syncing || pagesLoading}
          >
            Sync Pages from Meta
          </button>
        </div>
      </div>

      {tokenMissing && (
        <div className={`notice-banner ${styles.tokenBanner}`} role="alert">
          META_PAGE_TOKEN is not configured or is not usable. Configure the active Meta Pages token in{" "}
          <Link href="/ads-configuration">Noyau / Connections</Link> before syncing.
        </div>
      )}
      {syncError && <ErrorMessage>{syncError}</ErrorMessage>}
      {notice && <p className="success-message" role="status">{notice}</p>}
      {syncConfirmation && (
        <div className={styles.confirmation} role="group" aria-label="Confirm Pages sync">
          <p>Sync Facebook Pages, linked Instagram data, posts, comments, and insights from Meta now?</p>
          <div className={styles.confirmationActions}>
            <button
              className="button button-secondary"
              type="button"
              onClick={() => setSyncConfirmation(false)}
              disabled={syncing}
            >
              Cancel
            </button>
            <button
              className="button button-primary"
              type="button"
              onClick={() => void confirmSync()}
              disabled={syncing}
            >
              {syncing ? "Syncing…" : "Confirm & Sync Pages"}
            </button>
          </div>
        </div>
      )}

      <Panel
        title="Stored Pages"
        action={<span className="panel-kicker">MYSQL · READ ONLY UNTIL CONFIRMED</span>}
      >
        <p className="panel-copy">
          Stored page details are shown as returned; unavailable fields are not replaced with sample values. Select a page to load its stored posts, comments, and insights.
        </p>
        {pagesError && <ErrorMessage>{pagesError}</ErrorMessage>}
        {pagesLoading ? (
          <EmptyState>Loading stored Pages…</EmptyState>
        ) : pages.length === 0 ? (
          <EmptyState>No Pages are stored yet. Confirm a Meta sync to discover and store Pages.</EmptyState>
        ) : (
          <div className={styles.pageCards}>
            {pages.map((page) => (
              <button
                className={`${styles.pageCard} ${selectedPage?.page_id === page.page_id ? styles.pageCardSelected : ""}`}
                key={page.page_id}
                type="button"
                onClick={() => selectPage(page)}
                aria-pressed={selectedPage?.page_id === page.page_id}
              >
                <div className={styles.pageCardHeader}>
                  <div>
                    <p className={styles.pageName}>{displayValue(page.name)}</p>
                    <p className={styles.pageId}>Page ID: {page.page_id}</p>
                  </div>
                  <span className="status-tag">FACEBOOK</span>
                </div>
                <dl className={styles.pageMeta}>
                  <div><dt>Category</dt><dd>{displayValue(page.category)}</dd></div>
                  <div><dt>Followers</dt><dd>{displayValue(page.followers_count)}</dd></div>
                  <div><dt>Facebook fans</dt><dd>{displayValue(page.fan_count)}</dd></div>
                  <div><dt>Instagram</dt><dd>{displayValue(page.ig_username)}</dd></div>
                  <div><dt>Instagram followers</dt><dd>{displayValue(page.ig_followers_count)}</dd></div>
                  <div><dt>Website</dt><dd>{displayValue(page.website)}</dd></div>
                </dl>
              </button>
            ))}
          </div>
        )}
      </Panel>

      {selectedPage && (
        <Panel
          title={displayValue(selectedPage.name)}
          action={<span className="panel-kicker">PAGE ID · {selectedPage.page_id} <CopyButton value={selectedPage.page_id} label="Copy ID" /></span>}
        >
          <div className={styles.workspace}>
            <div className={styles.tabs} role="tablist" aria-label="Page workspace sections">
              {(["posts", "comments", "insights"] as const).map((tab) => (
                <button
                  key={tab}
                  id={`page-tab-${tab}`}
                  type="button"
                  role="tab"
                  aria-selected={activeTab === tab}
                  aria-controls={`page-panel-${tab}`}
                  onClick={() => setActiveTab(tab)}
                >
                  {tab[0].toUpperCase() + tab.slice(1)}
                </button>
              ))}
            </div>
            {workspaceError && <ErrorMessage>{workspaceError}</ErrorMessage>}
            {workspaceLoading ? (
              <EmptyState>Loading stored page data…</EmptyState>
            ) : (
              <>
                <section id={`page-panel-${activeTab}`} role="tabpanel" aria-labelledby={`page-tab-${activeTab}`}>
                  {activeTab === "posts" && (
                    <>
                      {posts.length === 0 ? (
                        <EmptyState>No stored posts for this Page.</EmptyState>
                      ) : (
                        <div className={styles.postList}>
                          {posts.map((post) => (
                            <article className={styles.postCard} key={post.post_id}>
                              <div className={styles.recordHeader}>
                                <span className="status-tag">{post.platform}</span>
                                <span className="table-subtext">{formatDate(post.created_time)}</span>
                              </div>
                              <div className={styles.recordTextRow}>
                                <p className={styles.recordText}>{displayValue(post.message)}</p>
                                {post.message && <CopyButton value={post.message} label="Copy post" />}
                              </div>
                              <div className={styles.recordDetails}>
                                <span>Likes: {displayValue(post.likes_count)}</span>
                                <span>Comments: {displayValue(post.comments_count)}</span>
                                <span>Shares: {displayValue(post.shares_count)}</span>
                                <span>Media: {displayValue(post.media_type)}</span>
                              </div>
                              {post.permalink_url && (
                                <a className={styles.recordLink} href={post.permalink_url} target="_blank" rel="noreferrer">
                                  Open post
                                </a>
                              )}
                            </article>
                          ))}
                        </div>
                      )}
                      <div className={styles.workspace}>
                        <h3>Publish New Post</h3>
                        <p className="panel-copy">Publishing creates a Facebook Page post on Meta. Review the message and confirm before publishing.</p>
                        {publishError && <ErrorMessage>{publishError}</ErrorMessage>}
                        <form className={styles.publishForm} onSubmit={preparePost}>
                          <label className="field">
                            <span>Post message</span>
                            <textarea
                              required
                              maxLength={2000}
                              rows={4}
                              value={publishText}
                              onChange={(event) => setPublishText(event.target.value)}
                            />
                          </label>
                          <button className="button button-secondary" type="submit" disabled={!publishText.trim() || publishing}>
                            Review post
                          </button>
                        </form>
                        {pendingPost && (
                          <div className={styles.confirmation} role="group" aria-label="Confirm page post">
                            <p>Publish this message to {displayValue(selectedPage.name)}?<br />{pendingPost}</p>
                            <div className={styles.confirmationActions}>
                              <button className="button button-secondary" type="button" onClick={() => setPendingPost("")} disabled={publishing}>
                                Cancel
                              </button>
                              <button className="button button-primary" type="button" onClick={() => void confirmPublish()} disabled={publishing}>
                                {publishing ? "Publishing…" : "Confirm & Publish"}
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    </>
                  )}
                  {activeTab === "comments" && (
                    comments.length === 0 ? (
                      <EmptyState>No stored comments for this Page.</EmptyState>
                    ) : (
                      <div className={styles.commentList}>
                        {comments.map((comment) => (
                          <article className={styles.commentCard} key={comment.comment_id}>
                            <div className={styles.recordHeader}>
                              <strong>{displayValue(comment.author_name)}</strong>
                              <span className="status-tag">{comment.platform}</span>
                            </div>
                            <div className={styles.recordTextRow}>
                              <p className={styles.recordText}>{displayValue(comment.message)}</p>
                              {comment.message && <CopyButton value={comment.message} label="Copy message" />}
                            </div>
                            <div className={styles.recordDetails}>
                              <span>Post: {comment.post_id} <CopyButton value={comment.post_id} label="Copy post ID" /></span>
                              <span>{formatDate(comment.created_time)}</span>
                              <span>{comment.is_replied ? "Replied" : "Not replied"}</span>
                            </div>
                            {replyError && pendingReply?.commentId === comment.comment_id && <ErrorMessage>{replyError}</ErrorMessage>}
                            <form className={styles.replyForm} onSubmit={(event) => prepareReply(event, comment.comment_id)}>
                              <label className="field">
                                <span>Reply</span>
                                <textarea
                                  required
                                  maxLength={2000}
                                  rows={2}
                                  value={replyTexts[comment.comment_id] ?? ""}
                                  onChange={(event) => setReplyTexts((previous) => ({
                                    ...previous,
                                    [comment.comment_id]: event.target.value,
                                  }))}
                                />
                              </label>
                              <button className="button button-secondary" type="submit" disabled={replying || !(replyTexts[comment.comment_id] ?? "").trim()}>
                                Review reply
                              </button>
                            </form>
                            {pendingReply?.commentId === comment.comment_id && (
                              <div className={styles.confirmation} role="group" aria-label="Confirm comment reply">
                                <p>Reply to {displayValue(comment.author_name)}?<br />{pendingReply.message}</p>
                                <div className={styles.confirmationActions}>
                                  <button className="button button-secondary" type="button" onClick={() => setPendingReply(null)} disabled={replying}>
                                    Cancel
                                  </button>
                                  <button className="button button-primary" type="button" onClick={() => void confirmReply()} disabled={replying}>
                                    {replying ? "Replying…" : "Confirm & Reply"}
                                  </button>
                                </div>
                              </div>
                            )}
                          </article>
                        ))}
                      </div>
                    )
                  )}
                  {activeTab === "insights" && (
                    insights.length === 0 ? (
                      <EmptyState>No stored insights for this Page.</EmptyState>
                    ) : (
                      <div className="table-wrap">
                        <table>
                          <thead>
                            <tr>
                              <th>Platform</th>
                              <th>Metric</th>
                              <th>Period</th>
                              <th>Value</th>
                              <th>End time</th>
                            </tr>
                          </thead>
                          <tbody>
                            {insights.map((insight) => (
                              <tr key={insight.id}>
                                <td>{insight.platform}</td>
                                <td>{displayValue(insight.metric_name)}</td>
                                <td>{displayValue(insight.period)}</td>
                                <td><div className={styles.insightValue}>{formatInsightValue(insight.value_json)}</div></td>
                                <td>{formatDate(insight.end_time)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )
                  )}
                </section>
              </>
            )}
          </div>
        </Panel>
      )}
    </>
  );
}

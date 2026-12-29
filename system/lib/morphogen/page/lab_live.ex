defmodule Morphogen.Page.LabLive do
  @moduledoc "The lab's pages (`Morphogen.Page`). Each has an address of its own, and shows what is new by itself."
  use Phoenix.LiveView
  import Morphogen.Page.Files, only: [said: 1]
  alias Morphogen.Page.{Chart, Drawing, Files, Flows, Running}

  # how often it looks whether maintain has written
  @every 5_000
  # and how often at what goes through a flow, while that is shown
  @beat 400

  @impl true
  def mount(_params, _session, socket) do
    config = Morphogen.Page.config()
    if connected?(socket), do: Process.send_after(self(), :look, @every)

    {:ok,
     socket
     |> assign(edit: config.edit, said: nil, beating: false)
     |> assign(dir: config.dir, links: config.links, now: DateTime.utc_now(), stamp: Files.stamp(config.dir))
     |> assign(looked(config.dir))}
  end

  @impl true
  def handle_params(params, _uri, s) do
    s = s |> assign(place(s.assigns.live_action, params)) |> assign(said: nil)
    {:noreply, if(s.assigns.view == :flows and connected?(s), do: beat(s), else: s)}
  end

  defp beat(%{assigns: %{beating: true}} = s), do: s

  defp beat(s) do
    Process.send_after(self(), :beat, @beat)
    assign(s, beating: true)
  end

  @impl true
  def handle_info(:look, s) do
    Process.send_after(self(), :look, @every)
    stamp = Files.stamp(s.assigns.dir)
    s = assign(s, now: DateTime.utc_now())
    # what runs is not in the files
    s = if s.assigns.view == :running, do: assign(s, live: Running.read()), else: s
    {:noreply, if(stamp == s.assigns.stamp, do: s, else: s |> assign(stamp: stamp) |> assign(looked(s.assigns.dir)))}
  end

  def handle_info(:beat, %{assigns: %{view: :flows, live: was}} = s) do
    now = Flows.read(was && was["name"])
    s = s |> assign(beating: false, live: now) |> beat()
    {:noreply, CascodeWeb.Map.live(s, now && "flow-" <> now["name"], Flows.moved(now, was))}
  end

  def handle_info(:beat, s), do: {:noreply, assign(s, beating: false)}

  # a click on a map leads to the part's own address
  @impl true
  def handle_event(
        "part",
        %{"part" => part},
        %{assigns: %{view: :flows, live: %{"name" => flow, "blocks" => blocks}}} = s
      ) do
    {:noreply, push_patch(s, to: Flows.at(flow, if(Enum.any?(blocks, &(&1["name"] == part)), do: part)))}
  end

  # the only thing that is changed from here, and only where the configuration says so
  def handle_event(
        "set",
        %{"block" => block, "setting" => setting, "to" => to} = given,
        %{assigns: %{edit: true, view: :flows, live: %{"name" => flow}}} = s
      ) do
    said = Flows.set(flow, block, setting, to, given["as"])
    {:noreply, assign(s, said: said, live: Flows.read(flow))}
  end

  def handle_event("set", _, s), do: {:noreply, s}

  def handle_event("part", %{"part" => part}, s) do
    known = with({:ok, m} <- s.assigns.map, do: Enum.any?(m.parts, &(&1.id == part)), else: (_ -> false))
    {:noreply, push_patch(s, to: map_at(if(known, do: part), s.assigns.show, s.assigns.laid))}
  end

  @doc false
  def looked(dir), do: %{status: Files.status(dir), map: Files.map(dir), papers: Files.papers(dir)}

  @doc false
  def place(view, params) do
    titles = %{
      bench: "Bench",
      questions: "Questions",
      question: "Question",
      changes: "Changes",
      predictions: "Predictions",
      papers: "Papers",
      map: "System map",
      running: "Running",
      flows: "Live map",
      settings: "Settings",
      options: "Options"
    }

    show = if params["show"] in ["tried", "stops", "unsafe"], do: String.to_existing_atom(params["show"]), else: :parts

    layout = if params["layout"] in ["web", "rings"], do: String.to_existing_atom(params["layout"]), else: :placed

    %{
      view: view,
      laid: layout,
      name: params["name"] || params["flow"],
      part: params["part"],
      show: show,
      page_title: titles[view],
      live: if(view == :running, do: Running.read(), else: if(view == :flows, do: Flows.read(params["flow"])))
    }
  end

  @impl true
  def render(assigns) do
    {status, map} = {assigns.status, assigns.map}
    questions = with({:ok, s} <- status, do: s.questions, else: (_ -> []))
    parts = with({:ok, m} <- map, do: Map.new(m.parts, &{&1.id, &1}), else: (_ -> %{}))

    assigns =
      assign(assigns,
        questions: questions,
        parts: parts,
        system: with({:ok, %{name: name}} <- map, do: name, else: (_ -> nil)),
        waiting: Enum.count(questions, &(waits_for(&1) != [])),
        running: Enum.count(questions, &running?/1)
      )

    ~H"""
    <div class="lab">
      <nav aria-label="Lab">
        <p class="brand">Morphogen</p>
        <p :if={@system} class="system">{@system}</p>
        <h2>System</h2>
        <.to to="/map" here={@view == :map}>Map</.to>
        <.to :if={Morphogen.Flow.names() != [] or @view == :flows} to="/flows" here={@view == :flows}>Live map</.to>
        <.to to="/running" here={@view == :running}>Running</.to>
        <.to to="/settings" here={@view == :settings}>Settings</.to>
        <.to to="/options" here={@view == :options}>Options</.to>
        <h2>Lab</h2>
        <.to to="/" here={@view == :bench} n={@running > 0 && "#{@running} in trial"}>Bench</.to>
        <.to to="/questions" here={@view in [:questions, :question]} n={@questions != [] && length(@questions)}>Questions</.to>
        <.to to="/changes" here={@view == :changes} n={@waiting > 0 && "#{@waiting} for you"}>Changes</.to>
        <.to to="/predictions" here={@view == :predictions}>Predictions</.to>
        <.to to="/papers" here={@view == :papers}>Papers</.to>
        <div :if={@links != []}>
          <h2>Elsewhere</h2>
          <a :for={{name, url} <- @links} href={url}>{name}</a>
        </div>
      </nav>
      <main>
        <.not_there :if={@view not in [:map, :settings, :options, :running, :flows, :papers]} file={@status} />
        <.not_there :if={@view in [:map, :settings, :options]} file={@map} of="map" />
        {page(assigns)}
      </main>
    </div>
    """
  end

  attr(:to, :string, required: true)
  attr(:here, :boolean, required: true)
  attr(:n, :any, default: nil)
  slot(:inner_block, required: true)

  defp to(assigns) do
    ~H"""
    <.link patch={@to} aria-current={@here && "page"}><span>{render_slot(@inner_block)}</span><small :if={@n}>{@n}</small></.link>
    """
  end

  attr(:file, :any, required: true)
  attr(:of, :string, default: "status")

  defp not_there(%{file: {:ok, _}} = assigns), do: ~H""

  defp not_there(%{file: :none} = assigns) do
    ~H"""
    <h1>Morphogen's lab</h1>
    <p>The lab shows what a system is made of, what is asked about it, and which answers held when they were tried.</p>
    <p class="note">maintain has written no {@of} here yet.</p>
    <h2>How to start</h2>
    <p>
      A step of <code>morphogen maintain</code> writes it. Point <code>dir:</code> of <code>page:</code> at the folder it writes into, and this page
      fills in by itself.
    </p>
    <.how_to_ask :if={@of == "status"} />
    """
  end

  defp not_there(assigns) do
    ~H"""
    <p class="note">The {@of} file could not be read: {elem(@file, 1)}.</p>
    """
  end

  defp how_to_ask(assigns) do
    ~H"""
    <p>
      A measure that stays beyond its limit is written as a work item, and <code>morphogen maintain</code> makes a question of it. To ask one
      yourself, run <code>morphogen ask "Why is it slow?"</code> in the system's checkout, then commit and push the file.
    </p>
    """
  end

  ## The pages

  defp page(%{view: :bench, status: {:ok, _}} = assigns) do
    assigns =
      assign(assigns,
        now_on: Enum.find(assigns.questions, &running?/1),
        yours: Enum.filter(assigns.questions, &(waits_for(&1) != [])),
        found:
          assigns.questions
          |> Enum.filter(&(&1.result && &1.result.at))
          |> Enum.sort_by(& &1.result.at, {:desc, DateTime})
          |> Enum.take(4)
      )

    ~H"""
    <section :if={@now_on} class="bench">
      <p class="top"><span>On the bench{of_part(@now_on, @parts)}</span><span>{since(@now_on, @now)}</span></p>
      <h1><.link patch={at(@now_on)}>{@now_on.question}</.link></h1>
      <dl>
        <div :for={{n, says} <- figures(@now_on)}><dt>{n}</dt><dd>{says}</dd></div>
      </dl>
      <p :if={best(@now_on) && measure(@now_on)}>The gain is measured in: {measure(@now_on)}.</p>
      <.steps q={@now_on} />
    </section>
    <section :if={!@now_on} class="bench free">
      <h1>The bench is free</h1>
      <p>When a measure stays beyond its limit, maintain asks why, and the trial of an answer runs here.</p>
    </section>
    <div class="two">
      <section>
        <h2>Waiting for your yes</h2>
        <p :if={@yours == []}>Nothing. A change that holds twice comes to you as a pull request, with its numbers.</p>
        <ul class="plain"><li :for={q <- @yours}><.link patch={at(q)}>{q.question}</.link> <.waits q={q} /></li></ul>
      </section>
      <section>
        <h2>Last found</h2>
        <p :if={@found == []}>Nothing yet.</p>
        <ul class="plain"><li :for={q <- @found}><.link patch={at(q)}>{q.question}</.link> <span class="quiet">{state(q)}</span></li></ul>
      </section>
    </div>
    <.how_to_ask :if={@questions == []} />
    <p :if={@status |> elem(1) |> Map.get(:said)} class="quiet">
      maintain's last step, {ago(elem(@status, 1).written, @now)}: <q>{elem(@status, 1).said}</q>
    </p>
    """
  end

  defp page(%{view: :questions, status: {:ok, _}} = assigns) do
    groups = Enum.group_by(assigns.questions, &group/1)
    titles = [waits: "Waiting for your yes", open: "Under way", merged: "Merged", done: "Finished with no change"]
    assigns = assign(assigns, groups: for({key, title} <- titles, qs = groups[key], do: {title, qs}))

    ~H"""
    <h1>Questions</h1>
    <p :if={@questions == []} class="note">Nothing is asked.</p>
    <.how_to_ask :if={@questions == []} />
    <section :for={{title, qs} <- @groups}>
      <h2>{title}</h2>
      <article :for={q <- qs} class="row">
        <div>
          <h3><.link patch={at(q)}>{q.question}</.link></h3>
          <p class="quiet">{state(q)}{of_part(q, @parts)}</p>
        </div>
        <.span :if={best(q)} gain={best(q).gain} measure={measure(q)} short />
        <p class="quiet when">{ago(q.asked_at, @now)}</p>
      </article>
    </section>
    """
  end

  defp page(%{view: :question, status: {:ok, _}} = assigns) do
    assigns = assign(assigns, q: Enum.find(assigns.questions, &(&1.name == assigns.name)))

    ~H"""
    <p :if={!@q} class="note">There is no question of that name.</p>
    <article :if={@q} class="question">
      <p class="quiet"><.link patch="/questions">Questions</.link>{of_part(@q, @parts)}</p>
      <h1>{@q.question}</h1>
      <p class="state">{state(@q)} <.waits q={@q} /></p>
      <.steps q={@q} />
      <section>
        <h2>Why it was asked</h2>
        <p>{@q.because || "No reason is written down."}</p>
        <dl :if={@q.evidence != []} class="facts"><div :for={{k, v} <- @q.evidence}><dt>{k}</dt><dd>{v}</dd></div></dl>
        <p class="quiet">Asked {moment(@q.asked_at, @now)}.</p>
      </section>
      <section :if={@q.answers != []}>
        <h2>Proposed answers</h2>
        <div :for={a <- @q.answers} class="answer">
          <p class="chance"><b>{percent(a.p)}</b> <small>chance given beforehand{a.by && ", by #{a.by}"}</small></p>
          <div>
            <h3>{a.name}</h3>
            <p>{a.says}</p>
            <p :if={a.because} class="quiet">{a.because}</p>
          </div>
        </div>
      </section>
      <section :if={@q.trial}>
        <h2>Trial</h2>
        <p>
          It measures {@q.trial.measure || "something that is not written down"}{@q.trial.better && "; #{@q.trial.better} is better"}{@q.trial.hours && ". It takes about #{said(@q.trial.hours)} hours"}.
        </p>
        <p :if={@q.registered_at} class="quiet">Question, answers and measure were fixed {moment(@q.registered_at, @now)}, before any result.</p>
        <p :if={!@q.result && @q.started} class="quiet">Started {moment(@q.started, @now)}.</p>
      </section>
      <.result :if={@q.result} result={@q.result} title="First trial" />
      <.result :if={@q.again && @q.again.result} result={@q.again.result} title="Second trial, by itself" />
      <p :if={@q.again && !@q.again.result && @q.again.started} class="quiet">Started for the second time {moment(@q.again.started, @now)}.</p>
      <.used :if={@q.live} live={@q.live} open={@q.live_pr_open} />
      <p :if={waits_for(@q) == [] && @q.pr}><.out url={@q.pr}>The pull request</.out></p>
    </article>
    """
  end

  defp page(%{view: :changes, status: {:ok, _}} = assigns) do
    changes =
      Enum.filter(assigns.questions, &(waits_for(&1) != [] or group(&1) == :merged or (&1.again != nil and held?(&1))))

    assigns = assign(assigns, changes: changes)

    ~H"""
    <h1>Changes</h1>
    <p>What was found that went into the system, or is on its way. Each needs your yes, is then looked at in use, and can be taken out again.</p>
    <p :if={@changes == []} class="note">No change yet.</p>
    <article :for={q <- @changes} class="change">
      <p class="state">{state(q)}</p>
      <h2><.link patch={at(q)}>{(best(q) && best(q).name) || q.name}</.link></h2>
      <p>{for a <- q.answers, best(q) && a.name == best(q).name, do: a.says}</p>
      <.span :if={best(q)} gain={to_go_by(q)} measure={measure(q)} />
      <p class="quiet">{q.question}{of_part(q, @parts)} <.waits q={q} /></p>
    </article>
    """
  end

  defp page(%{view: :predictions, status: {:ok, status}} = assigns) do
    assigns = assign(assigns, s: status.scores)

    ~H"""
    <h1>Predictions</h1>
    <p>Before a trial each answer is given a chance that it holds. This says how good those guesses are.</p>
    <p :if={!@s} class="note">No prediction is settled yet.</p>
    <div :if={@s}>
      <dl class="figures">
        <div><dt>{said(@s.settled)}</dt><dd>settled</dd></div>
        <div><dt>{said(@s.held)}</dt><dd>held</dd></div>
        <div><dt>{percent(@s.said)}</dt><dd>mean chance given</dd></div>
        <div><dt>{said(@s.brier)}</dt><dd>Brier score: 0 is perfect, and 0.25 is what saying 50 % of everything gives</dd></div>
      </dl>
      <table>
        <thead><tr><th>Chance given</th><th>Settled</th><th>Held</th></tr></thead>
        <tbody><tr :for={b <- @s.bands}><td>{b.band}</td><td>{said(b.settled)}</td><td>{said(b.held)}</td></tr></tbody>
      </table>
      <p :if={@s.settled < 20} class="quiet">Fewer than 20 are settled, so this says little yet.</p>
    </div>
    """
  end

  defp page(%{view: :papers, papers: {:ok, p}} = assigns) do
    {need, others} = p.claims |> Enum.filter(&(&1.state == "not testable here")) |> Enum.split_with(& &1.needs)
    in_state = fn states -> Enum.filter(p.claims, &(&1.state in states)) end

    assigns =
      assign(assigns,
        p: p,
        groups: [
          {"To be tried here", in_state.(["to test"]), "No test is written yet that this system could run."},
          {"Tried here", in_state.(["held here", "did not hold here", "not settled here"]), "None yet."},
          {"Could be tried if the system allowed one thing more", need, nil},
          {"Read, and not yet looked at for a test", in_state.(["predicted"]), nil}
        ],
        others: others,
        unread: Enum.reject(p.papers, & &1.read)
      )

    ~H"""
    <h1>Papers</h1>
    <p>
      New papers are looked through for what this system still asks. What one measured is a claim, kept with its words from the paper. A claim that could help
      here becomes a test, and the lab tries it: a paper's own numbers decide nothing.
    </p>
    <section :for={{title, claims, none} <- @groups} :if={claims != [] or none}>
      <h2>{title}</h2>
      <p :if={claims == []} class="quiet">{none}</p>
      <.claim :for={c <- claims} c={c} known={Enum.map(@questions, & &1.name)} />
    </section>
    <details :if={@others != []}>
      <summary>Read, with nothing to try here: {length(@others)}</summary>
      <.claim :for={c <- @others} c={c} known={[]} />
    </details>
    <details :if={@unread != []}>
      <summary>Found and not read: {length(@unread)}</summary>
      <ul class="plain"><li :for={x <- @unread}><.web url={x.url}>{x.title}</.web> <span class="quiet">{x.published}</span></li></ul>
    </details>
    <section :if={@p.goals != []}>
      <h2>What a claim is weighed by</h2>
      <p>Tests go by what a claim is worth to these goals, times the chance that it holds here, over the hours that the trial takes.</p>
      <table>
        <thead><tr><th>Goal</th><th>Weight</th><th>Why</th></tr></thead>
        <tbody><tr :for={g <- Enum.sort_by(@p.goals, & &1.weight, :desc)}><td><b>{human(g.name)}</b><br />{g.says}</td><td>{said(g.weight)}</td><td class="why">{g.because}</td></tr></tbody>
      </table>
      <p class="quiet">They and what is looked for stand in <code>research/watch.yaml</code>. A weight that is changed counts at once.</p>
    </section>
    <section>
      <h2>What it looks for</h2>
      <ul class="plain"><li :for={q <- @p.looks_for}>{q}</li></ul>
    </section>
    <p class="quiet">From arXiv, which has no part in this. No person has checked the claims. Written {ago(@p.written, @now)}.</p>
    """
  end

  defp page(%{view: :papers, papers: :none} = assigns) do
    ~H"""
    <h1>Papers</h1>
    <p>New papers can be looked through each day for what this system still asks, and what they measured can be tried here.</p>
    <p class="note">No paper has been read yet.</p>
    <p>
      It is off until <code>research:</code> stands under <code>maintain:</code> in <code>morphogen.local.yaml</code>, since a model reads them, which costs.
    </p>
    """
  end

  defp page(%{view: :papers, papers: {:error, why}} = assigns) do
    assigns = assign(assigns, why: why)
    ~H|<h1>Papers</h1><p class="note">The list of papers could not be read: {@why}.</p>|
  end

  defp page(%{view: :flows} = assigns) do
    ~H"<Flows.show flow={@live} part={@part} edit={@edit} said={@said} now={@now} />"
  end

  defp page(%{view: :map, map: {:ok, map}} = assigns) do
    chosen = Map.get(assigns.parts, assigns.part)
    lit = if chosen && assigns.show == :stops, do: Chart.stops(map, chosen.id), else: MapSet.new()
    asked = assigns.questions |> Enum.filter(& &1.of) |> Enum.frequencies_by(& &1.of)

    mark = fn p ->
      n = asked[p.id]

      cond do
        assigns.show == :stops and p.id in lit -> %{mark: "warn", about: "stops"}
        assigns.show == :unsafe and p.unsafe != [] -> unsafe(p)
        assigns.show == :tried and n -> %{mark: "on", about: "#{n} #{if n == 1, do: "question", else: "questions"}"}
        true -> %{about: may(p)}
      end
    end

    drawn = Drawing.of(map, assigns.laid, &title(&1, &2), mark)
    assigns = assign(assigns, m: map, drawn: drawn, chosen: chosen, lit: lit, asked: asked)

    ~H"""
    <h1>System map</h1>
    <p :if={@m.about}>{@m.about}</p>
    <div class="between">
      <div class="lenses" role="group" aria-label="What the map shows">
        <.link :for={{key, name} <- [parts: "Parts", tried: "Questions", stops: "What if it stops", unsafe: "What is unsafe"]} patch={map_at(@part, key, @laid)} aria-current={@show == key && "true"}>{name}</.link>
      </div>
      <div class="lenses" role="group" aria-label="How the parts are laid out">
        <.link :for={{key, name} <- [placed: "In order", web: "Web", rings: "Rings"]} patch={map_at(@part, @show, key)} aria-current={@laid == key && "true"}>{name}</.link>
      </div>
    </div>
    <p class="quiet">{lens(@show, @chosen)}</p>
    <div class={["mapped", room(@drawn)]}>
      <CascodeWeb.Map.map
        id="map"
        data={@drawn}
        selected={@chosen && @chosen.id}
        pick="part"
        assets="/assets"
        label={"The parts of #{@system || "the system"} and what uses what. The same parts are links beside it."}
      />
      <.part :if={@chosen} p={@chosen} m={@m} parts={@parts} questions={@questions} laid={@laid} />
      <section :if={!@chosen} class="part" id="part">
        <h2>Its parts</h2>
        <p class="quiet">Choose one, here or on the map, to see its settings and what could take its place.</p>
        <div :for={{name, all} <- groups(@m, @show)} :if={all != []}>
          <h3>{name}</h3>
          <p class="chips">
            <.link :for={p <- all} patch={map_at(p.id, @show, @laid)}>{title(p, nil)}</.link>
          </p>
        </div>
      </section>
    </div>
    <section :if={@chosen && @show == :stops}>
      <h2>Stops with {title(@chosen, nil)}</h2>
      <p :if={MapSet.size(@lit) == 1} class="quiet">Nothing else.</p>
      <p class="chips"><.link :for={p <- @m.parts} :if={p.id in @lit and p.id != @chosen.id} patch={map_at(p.id, :stops, @laid)}>{title(p, nil)}</.link></p>
    </section>
    <p class="quiet">From the catalog{@m.commit && " at #{String.slice(@m.commit, 0, 7)}"}, read {ago(@m.written, @now)}.</p>
    """
  end

  defp page(%{view: :settings, map: {:ok, map}} = assigns) do
    assigns = assign(assigns, with: Enum.filter(map.parts, &(&1.may_change != [])))

    ~H"""
    <h1>Settings</h1>
    <p>What may be changed in the system, how far, and what it is now. The lab tries other values of these; nothing else is touched.</p>
    <p :if={@with == []} class="note">The map allows no change yet.</p>
    <section :for={p <- @with}>
      <h2><.link patch={map_at(p.id, :parts)}>{title(p, @parts[p.parent])}</.link></h2>
      <p class="quiet">{p.about}</p>
      <.settings p={p} />
    </section>
    """
  end

  defp page(%{view: :options, map: {:ok, map}} = assigns) do
    # parts and roles that something could be put in place of; what may only be set is on Settings
    all = map.parts ++ Enum.map(map.roles, &Map.merge(&1, %{may_change: [], role: true, title: nil}))
    assigns = assign(assigns, shown: Enum.filter(all, &(&1.options != [])))

    ~H"""
    <h1>Options</h1>
    <p>
      What could fill a part or role, and where each option stands. <code>morphogen options find PART</code> looks for more.
    </p>
    <p>Only what has options is listed here. What may be changed in the other parts is on <.link patch="/settings">Settings</.link>.</p>
    <p :if={@shown == []} class="note">The map has no option yet.</p>
    <section :for={p <- @shown} class="part">
      <h2>
        <.link :if={!p[:role]} patch={map_at(p.id, :parts)}>{title(p, @parts[p.parent])}</.link>
        <span :if={p[:role]}>{title(p, nil)} <small>a role</small></span>
      </h2>
      <p :if={p.about}>Now: {p.about}</p>
      <.settings :if={p.may_change != []} p={p} />
      <div class="scroll">
        <table>
          <thead><tr><th>Option</th><th>Stands</th><th>Licence, version</th><th>Evidence</th></tr></thead>
          <tbody>
            <tr :for={o <- p.options}>
              <td><.web url={o.url}>{o.name}</.web><br /><small>{o.about}</small></td>
              <td>{o.stands || "?"}</td>
              <td>{o.licence || "licence not known"}<br /><small>{[o.version, o.date] |> Enum.filter(& &1) |> Enum.join(", ")}</small></td>
              <td class="why">
                <span :if={o.evidence == []}>none yet</span>
                <ul class="plain"><li :for={e <- Enum.reject(o.evidence, &source?/1)}><.web url={e.url}>{e.says}</.web></li></ul>
                <details :if={Enum.any?(o.evidence, &source?/1)}>
                  <summary>what its source says</summary>
                  <ul class="plain"><li :for={e <- Enum.filter(o.evidence, &source?/1)}><.web url={e.url}>{String.replace_prefix(e.says, "stated: ", "")}</.web></li></ul>
                </details>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
    """
  end

  defp page(%{view: :running} = assigns), do: ~H"<Running.show live={@live} now={@now} />"

  defp page(assigns), do: ~H""

  ## Pieces

  attr(:c, :map, required: true)
  attr(:known, :list, required: true, doc: "the names of the questions that have a page")

  defp claim(assigns) do
    ~H"""
    <article class="answer">
      <p class="chance">
        <b>{percent(@c.chance)}</b> <small>chance that it holds here</small>
        <small :if={@c.worth}><b>{percent(@c.worth)}</b> of the goals' weight, if it does</small>
        <small :if={h = Enum.find_value(@c.tests, & &1.hours)}><b>{said(h)} h</b> to try it</small>
      </p>
      <div>
        <h3>{@c.says}</h3>
        <p :if={@c.needs}><b>It would need:</b> {@c.needs}</p>
        <p :for={t <- @c.tests}>
          <b>The test{t.part && ", on #{human(t.part)}"}:</b> {t.change} <.link :if={t.name in @known} patch={at(t)}>{t.state || "see it"}</.link>
          <span :if={t.name not in @known} class="quiet">({t.state || "waiting"})</span>
        </p>
        <p :if={@c.state in ["held here", "did not hold here", "not settled here"]} class="state">{String.capitalize(@c.state)}.</p>
        <p :for={s <- @c.serves} class="quiet"><b>{human(s.goal)}</b>, {s.by}: {s.because}</p>
        <p :if={@c.reason} class="quiet">{@c.reason}</p>
        <p class="quiet"><.web url={@c.paper.url}>{@c.paper.title}</.web>{@c.paper.published && ", #{@c.paper.published}"}<span :if={@c.quote}>: <q>{@c.quote}</q></span></p>
      </div>
    </article>
    """
  end

  attr(:p, :map, required: true)

  defp settings(assigns) do
    ~H"""
    <div class="scroll">
      <table>
        <thead><tr><th>Setting</th><th>Now</th><th>May be</th><th>Why</th></tr></thead>
        <tbody>
          <tr :for={c <- @p.may_change}>
            <td>{(c.name && human(c.name)) || "the whole file"}<br /><small>{c.file}</small></td>
            <td><b>{c.value || "–"}</b></td>
            <td>
              <span :if={c.range}>{said(elem(c.range, 0))} to {said(elem(c.range, 1))}<.track :if={at_in(c)} at={at_in(c)} /></span>
              <span :if={c.choices != []}>{Enum.join(c.choices, ", ")}</span>
              <span :if={!c.range && c.choices == []}>anything</span>
            </td>
            <td class="why">{c.why}</td>
          </tr>
        </tbody>
      </table>
    </div>
    """
  end

  # where the value is between the two ends, in hundredths
  defp at_in(%{range: {a, b}, value: v}) when b > a and is_binary(v) do
    case Float.parse(v) do
      {n, ""} when n >= a and n <= b -> round((n - a) / (b - a) * 100)
      _ -> nil
    end
  end

  defp at_in(_), do: nil

  attr(:at, :integer, required: true)

  defp track(assigns) do
    ~H"""
    <svg class="track" viewBox="-4 0 108 10" width="108" height="10" aria-hidden="true"><path d="M0 5 H100" /><circle cx={@at} cy="5" r="4" /></svg>
    """
  end

  attr(:p, :map, required: true)
  attr(:m, :map, required: true)
  attr(:parts, :map, required: true)
  attr(:questions, :list, required: true)
  attr(:laid, :atom, required: true)

  defp part(assigns) do
    p = assigns.p
    uses = for %{from: from} = l <- assigns.m.links, from == p.id, do: {assigns.parts[l.to], l}
    used = for %{to: to} = l <- assigns.m.links, to == p.id, do: {assigns.parts[l.from], l}
    once = fn links -> Enum.uniq_by(links, &elem(&1, 0).id) end

    assigns =
      assign(assigns,
        uses: once.(uses),
        used: once.(used),
        inside: Enum.filter(assigns.m.parts, &(&1.parent == p.id and &1.kind != "API")),
        asked: Enum.filter(assigns.questions, &(&1.of == p.id)),
        holder: assigns.parts[p.parent]
      )

    ~H"""
    <section class="part" id="part">
      <h2>{title(@p, nil)}</h2>
      <p>{@p.about || "The map says nothing of it."}</p>
      <div :if={@p.unsafe != []}>
        <h3>What is unsafe</h3>
        <div :for={f <- @p.unsafe} class="note">
          <p>{f.says}</p>
          <ul class="plain"><li :for={e <- f.evidence}>{e}</li></ul>
        </div>
      </div>
      <div :if={@p.may_change != []}>
        <h3>Its settings</h3>
        <dl class="points">
          <div :for={c <- @p.may_change}>
            <dt>{(c.name && human(c.name)) || "The whole file"}</dt>
            <dd>
              <b>{c.value || "–"}</b>
              <span class="quiet">
                <span :if={c.range}>may be {said(elem(c.range, 0))} to {said(elem(c.range, 1))}<.track :if={at_in(c)} at={at_in(c)} /></span>
                <span :if={c.choices != []}>may be {Enum.join(c.choices, ", ")}</span>
                <span :if={!c.range && c.choices == []}>may be anything</span>
              </span>
              <span :if={c.why} class="quiet">{c.why}</span>
              <small>{c.file}</small>
            </dd>
          </div>
        </dl>
      </div>
      <div :if={@p.options != []}>
        <h3>What could take its place</h3>
        <ul class="plain">
          <li :for={o <- @p.options}><.web url={o.url}>{o.name}</.web> <span class="quiet">{Enum.join(Enum.filter([o.stands, o.licence], & &1), " · ")}</span></li>
        </ul>
        <p><.link patch="/options">What is known of each</.link></p>
      </div>
      <div class="two">
        <div>
          <.named laid={@laid} title="Is part of" parts={if(@holder && @holder.kind != "System", do: [@holder], else: [])} />
          <.named laid={@laid} title="Uses" parts={Enum.map(@uses, &elem(&1, 0))} />
          <.named laid={@laid} title="Is used by" parts={Enum.map(@used, &elem(&1, 0))} />
          <.named laid={@laid} title="Holds" parts={@inside} />
        </div>
        <div>
          <h3>Goals</h3>
          <p :if={@p.goals == []} class="quiet">None on the map.</p>
          <ul class="plain"><li :for={g <- @p.goals}>{g.says}{g.target && " (#{g.target})"}</li></ul>
          <h3>Questions about it</h3>
          <p :if={@asked == []} class="quiet">None{if !@p.trial, do: ", and it has no trial, so no answer could be tried"}.</p>
          <ul class="plain"><li :for={q <- @asked}><.link patch={at(q)}>{q.question}</.link> <span class="quiet">{state(q)}</span></li></ul>
        </div>
      </div>
    </section>
    """
  end

  attr(:title, :string, required: true)
  attr(:parts, :list, required: true)
  attr(:laid, :atom, required: true)

  defp named(assigns) do
    ~H"""
    <h3 :if={@parts != []}>{@title}</h3>
    <p :if={@parts != []} class="chips"><.link :for={p <- @parts} patch={map_at(p.id, :parts, @laid)}>{title(p, nil)}</.link></p>
    """
  end

  attr(:result, :map, required: true)
  attr(:title, :string, required: true)

  defp result(assigns) do
    ~H"""
    <section class="result">
      <h2>{@title}</h2>
      <p :if={@result.unsound} class="note">It says nothing: {@result.unsound}.</p>
      <div :for={a <- @result.answers} class="answer">
        <p class={["verdict", a.result]}><b>{verdict(a.result)}</b></p>
        <div>
          <h3>{a.name}</h3>
          <.span :if={a.gain} gain={a.gain} />
          <p :if={a.loses} class="quiet">What it may cost, by its own measure: {said(a.loses.is)} ({said(a.loses.from)} to {said(a.loses.to)}).</p>
          <p :if={a.why} class="quiet">{a.why}</p>
        </div>
      </div>
      <p :if={@result.at} class="quiet">{Calendar.strftime(@result.at, "%Y-%m-%d %H:%M")} UTC{@result.run && ", from the run #{@result.run}"}.</p>
    </section>
    """
  end

  attr(:gain, :any, required: true)
  attr(:short, :boolean, default: false)
  attr(:measure, :string, default: nil, doc: "what was measured, where the page does not say it beside")

  # a gain with how far it may be off, against no gain at all
  defp span(assigns) do
    g = assigns.gain
    most = Enum.max([abs(g.from), abs(g.to), abs(g.is), 1.0e-9]) * 1.1
    x = &Float.round(120 + &1 / most * 116, 1)
    assigns = assign(assigns, from: x.(g.from), to: x.(g.to), is: x.(g.is))

    ~H"""
    <figure class={["span", @from > 120 && "better", @to < 120 && "worse"]} title={@short && @measure && "Measured: #{@measure}"}>
      <svg viewBox="0 0 240 24" width="240" height="24" aria-hidden="true">
        <path d="M0 12 H240" class="base" /><path d="M120 2 V22" class="zero" /><path d={"M#{@from} 12 H#{@to}"} class="off" /><circle cx={@is} cy="12" r="5" />
      </svg>
      <figcaption>
        gain {said(@gain.is)}<span :if={!@short}> (95 % interval {said(@gain.from)} to {said(@gain.to)}; the upright line is no gain)</span>
        <span :if={!@short && @measure}><br />Measured: {@measure}.</span>
      </figcaption>
    </figure>
    """
  end

  attr(:live, :map, required: true)
  attr(:open, :boolean, required: true)

  defp used(assigns) do
    ~H"""
    <section>
      <h2>In use</h2>
      <p>{in_use(@live.result)} {@live.why}</p>
      <p :if={@live.measure} class="quiet">Measured: {@live.measure}.</p>
      <p :for={s <- @live.sides}>{s.said}: {said(s.cases)} cases{s.mean && ", mean #{said(s.mean)}"}.</p>
      <.span :if={@live.gain} gain={@live.gain} />
      <p :if={@live.taken_out == true && @open}>The pull request takes the change out.</p>
      <p :if={@live.taken_out == false}>The change is not taken out by itself: that is yours to do.</p>
    </section>
    """
  end

  attr(:q, :map, required: true)

  defp waits(assigns) do
    ~H"""
    <.out :for={{words, url} <- waits_for(@q)} url={url}>{words}</.out>
    """
  end

  attr(:url, :string, required: true)
  slot(:inner_block, required: true)

  # only an https address is a link
  defp out(assigns) do
    ok = match?({:ok, %URI{scheme: "https", host: h}} when is_binary(h) and h != "", URI.new(assigns.url))
    assigns = assign(assigns, ok: ok)

    ~H"""
    <a :if={@ok} href={@url} rel="noreferrer">{render_slot(@inner_block)}</a><span :if={!@ok}>{render_slot(@inner_block)}: {@url}</span>
    """
  end

  # a piece of a catalog's answer, and not what a trial or a paper found
  defp source?(e), do: String.starts_with?(e.says, "stated: ")

  attr(:url, :any, required: true)
  slot(:inner_block, required: true)

  # words, and a link where they have an address of the web (`Files` keeps no other)
  defp web(assigns) do
    ~H"""
    <a :if={@url} href={@url} rel="noreferrer">{render_slot(@inner_block)}</a><span :if={!@url}>{render_slot(@inner_block)}</span>
    """
  end

  attr(:q, :map, required: true)

  defp steps(assigns) do
    assigns =
      assign(assigns,
        at: step(assigns.q),
        names: ["Question", "Answers", "First trial", "Second trial", "Your yes", "In use"]
      )

    ~H"""
    <ol class="steps">
      <li :for={{name, i} <- Enum.with_index(@names)} class={[i < @at && "done", i == @at && "at"]} aria-current={i == @at && "step"}>{name}</li>
    </ol>
    """
  end

  defp step(q) do
    cond do
      group(q) == :merged -> 5
      waits_for(q) != [] -> 4
      q.closed or q.merged -> 6
      q.again && q.again.result == nil -> 3
      q.result -> if(held?(q), do: 3, else: 6)
      q.registered_at || q.started -> 2
      q.answers != [] -> 1
      true -> 0
    end
  end

  ## Words

  # the parts that are drawn, and so listed
  defp listed(m), do: m |> Drawing.parts() |> Enum.sort_by(&title(&1, nil))

  # the side list's groups; of what is unsafe, the words say what the colours of the drawing do
  defp groups(m, :unsafe) do
    {said, others} = Enum.split_with(listed(m), &(&1.unsafe != []))
    {unsafe, unknown} = Enum.split_with(said, &(unsafe(&1).mark == "warn"))
    [{"Unsafe", unsafe}, {"Not known", unknown}, {"Others", others}]
  end

  defp groups(m, _) do
    {may, others} = Enum.split_with(listed(m), &may/1)
    [{"With settings or options", may}, {"Others", others}]
  end

  # how much width a drawing in order needs: the page has two columns only where the map keeps it (lab.css)
  defp room(%{width: w}) when w > 1100, do: "full"
  defp room(%{width: w}) when w > 740, do: "broad"
  defp room(_), do: nil

  # where it can be made another: its settings, and what could take its place
  defp may(p) do
    said =
      for {n, one, more} <- [{length(p.may_change), "setting", "settings"}, {length(p.options), "option", "options"}],
          n > 0,
          do: "#{n} #{if n == 1, do: one, else: more}"

    if said != [], do: Enum.join(said, ", ")
  end

  defp unsafe(p),
    do:
      if(Enum.any?(p.unsafe, & &1.known), do: %{mark: "warn", about: "unsafe"}, else: %{mark: "on", about: "not known"})

  defp lens(:parts, _),
    do:
      "An arrow leads from a part to what it uses. Under a name is how many settings it has and how many options for its place."

  defp lens(:tried, _), do: "Blue parts have been asked about. Most of what the lab does not know is in the others."

  defp lens(:unsafe, _),
    do:
      "Orange: a stranger's words could make it act, since it reads them, has private data and acts outside. Blue: the map does not say whether it has all three. Of a part that is not an agent nothing is known unless the map says it."

  defp lens(:stops, nil), do: "Choose a part to see what stops with it."

  defp lens(:stops, p),
    do: "If #{title(p, nil)} stops, so does what is orange, since it needs it. What only uses it goes on without."

  defp map_at(part, show, layout \\ :placed) do
    path = if part, do: "/map/" <> URI.encode(part, &URI.char_unreserved?/1), else: "/map"
    asked = if(show == :parts, do: [], else: [show: show]) ++ if(layout == :placed, do: [], else: [layout: layout])
    if asked == [], do: path, else: path <> "?" <> URI.encode_query(asked)
  end

  defp at(q), do: "/questions/" <> URI.encode(q.name, &URI.char_unreserved?/1)

  defp title(%{title: title}, _) when is_binary(title), do: title
  defp title(p, %{name: holder}), do: p.name |> String.replace_prefix(holder <> "-", "") |> human()
  defp title(p, nil), do: human(p.name)

  defp human(name) do
    words = name |> String.replace(["-", "_"], " ") |> String.trim()
    String.capitalize(String.first(words) || "") <> String.slice(words, 1..-1//1)
  end

  defp of_part(%{of: nil}, _), do: ""
  defp of_part(%{of: of}, parts), do: " · " <> title(parts[of] || %{name: of |> String.split("/") |> List.last()}, nil)

  defp measure(q), do: q.trial && q.trial.measure

  # what a trial that runs is known by
  defp figures(q) do
    a = best(q) || (q.result && List.first(q.result.answers))
    guess = List.first((q.again && q.again.answers) || []) || List.first(q.answers)

    [
      guess && guess.p && {percent(guess.p), "chance given that it holds"},
      a && a.gain && {said(a.gain.is), "gain in the first trial (#{said(a.gain.from)} to #{said(a.gain.to)})"},
      a && a.pairs && {said(a.pairs), "pairs in the first trial"},
      q.trial && q.trial.hours && {said(q.trial.hours) <> " h", "a trial takes"}
    ]
    |> Enum.filter(& &1)
    |> Enum.take(4)
  end

  defp since(q, now) do
    case (q.again && q.again.started) || q.started || q.registered_at do
      nil -> ""
      t -> "Started #{ago(t, now)}"
    end
  end

  defp running?(q), do: step(q) in [2, 3] and not q.closed

  defp held?(q), do: q.result != nil and Enum.any?(q.result.answers, &(&1.result == "holds"))

  # the gain of the second trial, where there is one: the first is flattered, since the answer was chosen by it
  defp to_go_by(q) do
    a = best(q)
    again = q.again && q.again.result
    second = again && Enum.find(again.answers, &(&1.name == a.name and &1.gain != nil))
    (second || a).gain
  end

  # the answer that was put in, or that held with the most gain
  defp best(%{result: nil}), do: nil

  defp best(%{result: r}) do
    with_gain = Enum.filter(r.answers, & &1.gain)

    Enum.find(with_gain, &(&1.name == r.put_in)) ||
      with_gain |> Enum.filter(&(&1.result == "holds")) |> Enum.max_by(& &1.gain.is, fn -> nil end)
  end

  defp group(q) do
    cond do
      waits_for(q) != [] -> :waits
      q.merged and q.result != nil and q.result.put_in != nil -> :merged
      q.merged or q.closed -> :done
      q.result != nil and q.again == nil and not held?(q) -> :done
      true -> :open
    end
  end

  defp waits_for(q) do
    change = if q.pr && not q.merged && not q.closed, do: [{"The pull request", q.pr}], else: []
    change ++ if(q.live_pr && q.live_pr_open, do: [{"The pull request on its use", q.live_pr}], else: [])
  end

  defp state(q) do
    cond do
      waits_for(q) != [] ->
        "Waits for your yes or no."

      group(q) == :merged ->
        "Merged. " <> in_use(q.live && q.live.result)

      q.merged ->
        "Answered; what was found is merged, with no change."

      q.closed ->
        "Its pull request was closed without a merge."

      q.result && q.again && !q.again.result ->
        "A change held once. It is being tried once more."

      q.result ->
        "Answered: " <> (q.result.answers |> Enum.map(&"#{&1.name} #{verdict(&1.result)}") |> Enum.join(", ")) <> "."

      q.registered_at || q.started ->
        "In trial: no result yet."

      q.answers != [] ->
        "A change is proposed. Its trial has not started."

      true ->
        "Asked. No change is proposed yet."
    end
  end

  defp in_use("helped"), do: "It helped in use."
  defp in_use("worse"), do: "It is worse in use."
  defp in_use("unknown"), do: "Whether it helps in use is not known."
  defp in_use(_), do: "Not judged in use yet."

  defp verdict("holds"), do: "held"
  defp verdict("fails"), do: "did not hold"
  defp verdict("undecided"), do: "not settled"
  defp verdict(other), do: other || "?"

  defp percent(p) when is_number(p), do: "#{round(p * 100)} %"
  defp percent(_), do: "?"

  defp moment(nil, _), do: "at an unknown time"
  defp moment(t, now), do: "#{Calendar.strftime(t, "%Y-%m-%d %H:%M")} UTC (#{ago(t, now)})"

  @doc false
  def ago(nil, _), do: ""

  def ago(t, now) do
    case DateTime.diff(now, t) do
      s when s < 120 -> "just now"
      s when s < 7_200 -> "#{div(s, 60)} minutes ago"
      s when s < 172_800 -> "#{div(s, 3600)} hours ago"
      s -> "#{div(s, 86_400)} days ago"
    end
  end
end

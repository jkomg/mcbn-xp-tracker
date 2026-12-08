#!/usr/bin/env ruby
# Run with: ruby scripts/test-deploy-workflow-helper.rb
# Ruby standard library only; the dev steps also need bash, git, jq and python3.
# Exercise the actual workflow shell steps after checking out an older app commit,
# then the dev workflow's own gates with fake gh, gcloud, docker and webhook.
require 'yaml'
require 'json'
require 'socket'
require 'tmpdir'
require 'fileutils'
require 'open3'

ROOT = File.expand_path('..', __dir__)

def run!(env, command, directory)
  output, status = Open3.capture2e(env, 'bash', '-e', '-o', 'pipefail', '-c', command, chdir: directory)
  raise "Command failed: #{command}\n#{output}" unless status.success?
  output
end

def check(condition, message)
  raise message unless condition
end

def workflow_file(name)
  YAML.load_file(File.join(ROOT, '.github/workflows', name))
end

# Fill ${{ a || b }} from a fixture context. An unknown name is a test error.
def render(value, context)
  value.to_s.gsub(/\$\{\{\s*(.*?)\s*\}\}/) do
    Regexp.last_match(1).split('||').map { |name| context.fetch(name.strip).to_s }.find { |v| !v.empty? }.to_s
  end
end

def run_step(step, context, env, directory)
  step_env = (step['env'] || {}).map { |key, value| [key, render(value, context)] }.to_h
  Open3.capture2e(env.merge(step_env), 'bash', '-e', '-o', 'pipefail', '-c',
                  render(step.fetch('run'), context), chdir: directory)
end

def fake(bin, name, body)
  File.write(File.join(bin, name), "#!/usr/bin/env bash\n#{body}")
  FileUtils.chmod(0755, File.join(bin, name))
end

# A job-level `if`, evaluated by Ruby: the operators used here mean the same.
def job_runs?(job, context)
  expression = job.fetch('if').tr("\n", ' ').gsub(/github\.[a-z_.]+/) { |name| context.fetch(name).inspect }
  eval(expression) # rubocop:disable Security/Eval -- a file from this repository
end

%w[deploy-web-dev.yml deploy-web.yml].each do |name|
  workflow = workflow_file(name)
  steps = workflow.fetch('jobs').values.first.fetch('steps')
  helper_checkout = steps.find { |s| s['name'] == 'Checkout workflow helper' }
  if helper_checkout
    raise "#{name}: helper must come from workflow SHA" unless helper_checkout.dig('with', 'ref') == '${{ github.workflow_sha }}'
    # Sharing the workspace with the app checkout left the Docker build without
    # apps/ and failed every deploy from #453 until #456.
    helper_path = helper_checkout.dig('with', 'path').to_s
    raise "#{name}: helper checkout needs its own path" if helper_path.empty? || helper_path == '.'
  end
  prepare = steps.find { |s| s['name'] == 'Preserve deploy helper' }
  app_checkout = steps.find { |s| s['name'] == 'Checkout' }
  deploy = steps.find { |s| s.fetch('run', '').include?('gcloud run deploy') }
  if helper_checkout && prepare
    raise "#{name}: incorrect checkout order" unless steps.index(helper_checkout) < steps.index(prepare) && steps.index(prepare) < steps.index(app_checkout)
  end
  raise "#{name}: app SHA changed" unless app_checkout.dig('with', 'ref') == '${{ steps.sha.outputs.sha }}'
  if name == 'deploy-web.yml'
    [helper_checkout, prepare, app_checkout, deploy].compact.each do |step|
      raise "#{name}: superseded gate missing" unless step['if'] == "steps.sha.outputs.superseded == 'false'"
    end
  end

  Dir.mktmpdir('deploy-helper-regression') do |tmp|
    app = File.join(tmp, 'app')
    runner_temp = File.join(tmp, 'runner-temp')
    bin = File.join(tmp, 'bin')
    FileUtils.mkdir_p([app, runner_temp, bin])
    env = {'RUNNER_TEMP' => runner_temp, 'GITHUB_WORKSPACE' => app, 'PATH' => "#{bin}:#{ENV.fetch('PATH')}", 'DEPLOY_ARGS' => File.join(tmp, 'args')}
    run!(env, 'git init -q && git config user.email regression@example.invalid && git config user.name Regression', app)
    File.write(File.join(app, 'app.txt'), 'old application revision')
    run!(env, 'git add app.txt && git commit -qm "Old app without deploy helper"', app)
    old_sha = run!(env, 'git rev-parse HEAD', app).strip
    # The helper checkout, at its own path inside the workspace.
    helper_scripts = File.join(app, helper_path || '.', 'scripts')
    FileUtils.mkdir_p(helper_scripts)
    # Only what the sparse checkout names is available to the preserve step.
    helper_checkout.dig('with', 'sparse-checkout').split.each do |file|
      FileUtils.cp(File.join(ROOT, file), helper_scripts)
    end
    run!(env, prepare.fetch('run'), app) if prepare
    FileUtils.rm_rf(File.join(app, helper_path)) if helper_path
    raise 'Historical app unexpectedly contains helper' if File.exist?(File.join(app, 'scripts/cloud-run-deploy-retry.sh'))

    File.write(File.join(bin, 'gcloud'), "#!/usr/bin/env bash\nprintf '%s\\n' \"$@\" > \"$DEPLOY_ARGS\"\n")
    FileUtils.chmod(0755, File.join(bin, 'gcloud'))
    # Render expressions to inert values; no credentials or live gcloud calls.
    command = deploy.fetch('run').gsub(/\$\{\{\s*(.*?)\s*\}\}/) do
      Regexp.last_match(1).strip == 'steps.sha.outputs.sha' ? old_sha : 'fixture-value'
    end
    run!(env, command, app)
    args = File.readlines(env.fetch('DEPLOY_ARGS'), chomp: true)
    raise 'Deployment did not use requested historical image' unless args.include?("fixture-value:#{old_sha}")
    raise 'Application checkout changed' unless run!(env, 'git rev-parse HEAD', app).strip == old_sha
    puts "PASS #{name}: deploys historical app with preserved workflow helper"
  end
end

# --- The dev workflow's own gates (#499) -------------------------------------

REPO = 'jkomg/mcbn-xp-tracker'
dev = workflow_file('deploy-web-dev.yml')
prod = workflow_file('deploy-web.yml')
dev_job = dev.fetch('jobs').fetch('deploy-dev')
prod_job = prod.fetch('jobs').fetch('deploy')
dev_steps = dev_job.fetch('steps')

def step_named(steps, name)
  steps.find { |s| s['name'] == name } || raise("missing step: #{name}")
end

check(dev['concurrency'] == { 'group' => 'deploy-web-dev', 'cancel-in-progress' => false, 'queue' => 'max' },
      'dev deploys must be serialized without cancelling or dropping runs')
check(dev_job['permissions'].is_a?(Hash) && dev_job['permissions'].values.uniq == ['read'],
      'dev job permissions must be read only')
puts 'PASS dev: one queued deploy slot, read-only permissions'

order = ['Checkout workflow helper', 'Preserve deploy helper', 'Resolve deploy SHA', 'Checkout',
         'Authenticate to GCP', 'Set up gcloud CLI', 'Configure Docker for Artifact Registry',
         'Build image (linux/amd64)', 'Push image', 'Deploy to dev Cloud Run service',
         'Verify serving revision', 'Smoke-test dev startup', 'Notify Discord']
check(dev_steps.map { |s| s['name'] } == order, 'dev step list changed; review the superseded gates')
order[3..-2].each do |name|
  check(step_named(dev_steps, name)['if'] == "steps.sha.outputs.superseded == 'false'", "dev #{name}: superseded gate missing")
end
order[0..2].each { |name| check(!step_named(dev_steps, name).key?('if'), "dev #{name}: must run for skipped runs too") }
dev_steps.each do |step|
  script = step['run'].to_s
  check(!script.match?(/update-traffic|--to-latest/), "dev #{step['name']}: must not reroute traffic")
  check(!script.match?(/\$\{\{[^}]*(github\.event|ref_name|head_ref|steps\.sha\.outputs\.branch)/),
        "dev #{step['name']}: untrusted event data interpolated into shell")
  check(!step['continue-on-error'] || step['name'] == 'Notify Discord', "dev #{step['name']}: failures must count")
end
puts 'PASS dev: deploy steps gated, no traffic mutation, no event data in shell'

# Job-level skips are what keep a run from counting as success for promotion.
base = { 'github.repository' => REPO, 'github.event_name' => 'workflow_run',
         'github.sha' => 'tip', 'github.event.workflow_run.conclusion' => 'success',
         'github.event.workflow_run.head_repository.full_name' => REPO,
         'github.event.workflow_run.head_branch' => 'main',
         'github.event.workflow_run.head_sha' => 'tip' }
{
  'current main' => [{}, true],
  'main already superseded' => [{ 'github.event.workflow_run.head_sha' => 'older' }, false],
  'feature branch' => [{ 'github.event.workflow_run.head_branch' => 'feat/x',
                         'github.event.workflow_run.head_sha' => 'other' }, true],
  'failed CI' => [{ 'github.event.workflow_run.conclusion' => 'failure' }, false],
  'fork' => [{ 'github.event.workflow_run.head_repository.full_name' => 'fork/mcbn-xp-tracker',
               'github.event.workflow_run.head_branch' => 'feat/x' }, false],
  'fork branch named main' => [{ 'github.event.workflow_run.head_repository.full_name' => 'fork/mcbn-xp-tracker' }, false],
  'manual dispatch' => [{ 'github.event_name' => 'workflow_dispatch', 'github.event.workflow_run.conclusion' => '',
                          'github.event.workflow_run.head_repository.full_name' => '',
                          'github.event.workflow_run.head_branch' => '',
                          'github.event.workflow_run.head_sha' => '' }, true],
  'another repository' => [{ 'github.repository' => 'fork/mcbn-xp-tracker' }, false]
}.each do |label, (changes, expected)|
  check(job_runs?(dev_job, base.merge(changes)) == expected, "dev job condition wrong for #{label}")
end
%w[success failure skipped cancelled].each do |conclusion|
  runs = job_runs?(prod_job, base.merge('github.event.workflow_run.conclusion' => conclusion))
  check(runs == (conclusion == 'success'), "prod must not promote a #{conclusion} dev run")
end
triggers = prod['on'] || prod[true] # YAML 1.1 reads a bare `on` key as true
check(triggers.dig('workflow_run', 'branches') == ['main'], 'prod must stay filtered to main')
puts 'PASS dev: forks and already-superseded main runs conclude skipped, which prod does not promote'

lookup = ->(steps) { step_named(steps, 'Resolve deploy SHA')['run'].lines.map(&:strip).grep(/^TIP=\$\(gh api "repos/) }
check(lookup.call(dev_steps).length == 1 && lookup.call(dev_steps) == lookup.call(prod_job['steps']),
      'dev and prod must look up the main tip the same way')

def resolve(steps, tip_env, sha:, branch:, event:)
  Dir.mktmpdir('resolve') do |tmp|
    fake(tmp, 'gh', <<~'SH')
      printf '%s\n' "$@" >> "$GH_CALLS"
      [ -n "$FAKE_GH_FAIL" ] && { echo "HTTP 502" >&2; exit 1; }
      if [ "$2" = graphql ]; then printf '%s\n' "$FAKE_BRANCH_TIP"; else printf '%s\n' "$FAKE_MAIN_TIP"; fi
    SH
    output = File.join(tmp, 'output')
    calls = File.join(tmp, 'calls')
    [output, calls].each { |f| FileUtils.touch(f) }
    env = { 'PATH' => "#{tmp}:#{ENV.fetch('PATH')}", 'GITHUB_OUTPUT' => output,
            'GITHUB_STEP_SUMMARY' => File.join(tmp, 'summary'), 'GH_CALLS' => calls,
            'GITHUB_REPOSITORY' => REPO, 'FAKE_GH_FAIL' => '', 'FAKE_MAIN_TIP' => '',
            'FAKE_BRANCH_TIP' => '' }.merge(tip_env)
    dispatch = event == 'workflow_dispatch'
    context = { 'github.token' => 'fixture', 'github.repository' => REPO, 'github.event_name' => event,
                'github.sha' => dispatch ? sha : 'tip-when-created',
                'github.ref_name' => dispatch ? branch : 'main',
                'github.event.workflow_run.head_sha' => dispatch ? '' : sha,
                'github.event.workflow_run.head_branch' => dispatch ? '' : branch }
    log, status = run_step(step_named(steps, 'Resolve deploy SHA'), context, env, tmp)
    outputs = File.readlines(output, chomp: true).map { |line| line.split('=', 2) }.to_h
    [status.success?, outputs, File.read(calls), log, Dir.children(tmp)]
  end
end

[['same', 'false'], ['newer', 'true']].each do |tip, expected|
  [dev_steps, prod_job['steps']].each do |steps|
    ok, outputs, = resolve(steps, { 'FAKE_MAIN_TIP' => tip }, sha: 'same', branch: 'main', event: 'workflow_run')
    expected_ok = steps.equal?(dev_steps) ? expected == 'false' : true
    check(ok == expected_ok && outputs['superseded'] == expected && outputs['sha'] == 'same', "main tip #{tip}: unsafe conclusion for superseded=#{expected}")
  end
end
[['same', 'false'], ['newer', 'true'], ['', 'true']].each do |tip, expected|
  ok, outputs, calls, = resolve(dev_steps, { 'FAKE_BRANCH_TIP' => tip }, sha: 'same', branch: 'feat/x', event: 'workflow_run')
  check(ok == (expected == 'false') && outputs['superseded'] == expected && outputs['tip'] == tip, "branch tip '#{tip}': unsafe promotion signal for superseded=#{expected}")
  check(calls.include?("ref=refs/heads/feat/x\n"), 'branch head must be looked up by full ref')
end
%w[main feat/x].each do |branch|
  ok, outputs, = resolve(dev_steps, { 'FAKE_GH_FAIL' => '1' }, sha: 'same', branch: branch, event: 'workflow_run')
  check(!ok && !outputs.key?('superseded'), "#{branch}: an API error must fail, not skip or deploy")
  ok, outputs, calls, = resolve(dev_steps, { 'FAKE_GH_FAIL' => '1' }, sha: 'old', branch: branch, event: 'workflow_dispatch')
  check(ok && outputs['superseded'] == 'false' && calls.empty?, "#{branch}: manual dispatch must proceed")
end
hostile = 'x$(touch${IFS}pwned)`touch${IFS}pwned`";touch${IFS}pwned;"'
ok, outputs, calls, _, files = resolve(dev_steps, { 'FAKE_BRANCH_TIP' => 'same' }, sha: 'same', branch: hostile, event: 'workflow_run')
check(ok && outputs['branch'] == hostile && calls.include?("ref=refs/heads/#{hostile}\n") && !files.include?('pwned'),
      'a branch name must stay data')
puts 'PASS dev: superseded main, moved and deleted branches fail closed; API errors and manual dispatch handled'

def verify(step, service:, revisions:, digests: '')
  Dir.mktmpdir('verify') do |tmp|
    fake(tmp, 'gcloud', <<~'SH')
      printf '%s\n' "$*" >> "$FAKE/calls"
      case "$1 $2 $3" in
        "run services describe") cat "$FAKE/service.json" ;;
        "run revisions describe") cat "$FAKE/revision-$4.json" ;;
        *) echo "unexpected gcloud call: $*" >&2; exit 99 ;;
      esac
    SH
    fake(tmp, 'docker', "[ \"$1 $2\" = 'image inspect' ] && cat \"$FAKE/digests\"\n")
    File.write(File.join(tmp, 'service.json'), service.is_a?(String) ? service : JSON.generate(service)) if service
    revisions.each do |name, (image, digest)|
      File.write(File.join(tmp, "revision-#{name}.json"),
                 JSON.generate('spec' => { 'containers' => [{ 'image' => image }] }, 'status' => { 'imageDigest' => digest }))
    end
    File.write(File.join(tmp, 'digests'), digests)
    FileUtils.touch(File.join(tmp, 'calls'))
    context = { 'env.REGISTRY' => 'registry/app', 'env.SERVICE_NAME' => 'svc', 'env.REGION' => 'region',
                'steps.sha.outputs.sha' => 'abc' }
    log, status = run_step(step, context, { 'PATH' => "#{tmp}:#{ENV.fetch('PATH')}", 'FAKE' => tmp }, tmp)
    calls = File.readlines(File.join(tmp, 'calls'))
    check(calls.all? { |c| c.match?(/^run (services|revisions) describe /) }, "verification must only read: #{calls}")
    [status.success?, log]
  end
end

verify_step = step_named(dev_steps, 'Verify serving revision')
serving = ->(*traffic, ready: 'r2') { { 'status' => { 'latestReadyRevisionName' => ready, 'traffic' => traffic } } }
full = { 'revisionName' => 'r2', 'percent' => 100, 'latestRevision' => true }
good = { 'r1' => ['registry/app:old', 'registry/app@sha256:old'], 'r2' => ['registry/app:abc', 'registry/app@sha256:new'] }
{
  'new revision serving' => [{ service: serving.call(full), revisions: good }, true],
  'LATEST without a name' => [{ service: serving.call({ 'latestRevision' => true, 'percent' => 100 }), revisions: good }, true],
  'tagged zero-percent entry' => [{ service: serving.call(full, { 'revisionName' => 'r1', 'tag' => 'x' }), revisions: good }, true],
  'image reported by pushed digest' => [{ service: serving.call(full), revisions: { 'r2' => ['registry/app@sha256:new', 'registry/app@sha256:new'] },
                                          digests: "registry/app@sha256:new\n" }, true],
  'traffic pinned to the old revision' => [{ service: serving.call({ 'revisionName' => 'r1', 'percent' => 100 }), revisions: good }, false],
  'split traffic' => [{ service: serving.call({ 'revisionName' => 'r2', 'percent' => 50 }, { 'revisionName' => 'r1', 'percent' => 50 }), revisions: good }, false],
  'old image' => [{ service: serving.call(full), revisions: { 'r2' => good['r1'] }, digests: "registry/app@sha256:new\n" }, false],
  'no digest and wrong image' => [{ service: serving.call(full), revisions: { 'r2' => ['registry/app:old', ''] }, digests: "\n" }, false],
  'no traffic' => [{ service: serving.call, revisions: good }, false],
  'service lookup fails' => [{ service: nil, revisions: good }, false],
  'malformed service' => [{ service: 'not json', revisions: good }, false],
  'revision lookup fails' => [{ service: serving.call(full), revisions: {} }, false]
}.each do |label, (fixture, expected)|
  ok, log = verify(verify_step, **fixture)
  check(ok == expected, "serving verification wrong for #{label}:\n#{log}")
end
puts 'PASS dev: only a revision serving the requested image passes verification, read only'

# The Notify step as written, from the preserved helper, after an old app checkout.
def notify(dev_steps, changes)
  server = TCPServer.new('127.0.0.1', 0)
  posted = []
  thread = Thread.new do
    loop do
      client = server.accept
      method, path, = client.gets.split
      length = 0
      while (line = client.gets) && line != "\r\n"
        length = line.split(':', 2)[1].to_i if line.downcase.start_with?('content-length:')
      end
      body = client.read(length)
      reply = if path == '/hook'
                posted << JSON.parse(body)
                ''
              elsif method == 'POST'
                JSON.generate('data' => { 'repository' => { 'issues' => {
                  'pageInfo' => { 'hasNextPage' => false }, 'nodes' => [{
                    'number' => 486, 'title' => 'Reset', 'body' => "## Staff test plan\nEnvironment: dev-web\nWhere: here\nSteps: go\nExpected: ok\nReport: here",
                    'closedByPullRequestsReferences' => { 'pageInfo' => { 'hasNextPage' => false }, 'nodes' => [{
                      'number' => 496, 'state' => 'MERGED', 'mergeCommit' => { 'oid' => changes.fetch('steps.sha.outputs.sha') },
                      'repository' => { 'nameWithOwner' => REPO } }] } }] } } })
              else
                JSON.generate('commit' => { 'message' => 'Fixture commit' })
              end
      client.print "HTTP/1.1 200 OK\r\nContent-Length: #{reply.bytesize}\r\nConnection: close\r\n\r\n#{reply}"
      client.close
    end
  end
  url = "http://127.0.0.1:#{server.addr[1]}"
  Dir.mktmpdir('notify') do |tmp|
    app = File.join(tmp, 'app')
    runner_temp = File.join(tmp, 'runner-temp')
    FileUtils.mkdir_p([File.join(app, '.deploy-helper/scripts'), runner_temp])
    step_named(dev_steps, 'Checkout workflow helper').dig('with', 'sparse-checkout').split.each do |file|
      FileUtils.cp(File.join(ROOT, file), File.join(app, '.deploy-helper/scripts'))
    end
    env = { 'RUNNER_TEMP' => runner_temp, 'GITHUB_REPOSITORY' => REPO, 'GITHUB_RUN_ID' => '1',
            'GITHUB_SERVER_URL' => 'https://github.com', 'GITHUB_API_URL' => url,
            'GITHUB_GRAPHQL_URL' => "#{url}/graphql", 'no_proxy' => '127.0.0.1' }
    run!(env, step_named(dev_steps, 'Preserve deploy helper').fetch('run'), app)
    # The app checkout removes the helper, and may carry its own same-named file.
    FileUtils.rm_rf(File.join(app, '.deploy-helper'))
    FileUtils.mkdir_p(File.join(app, 'scripts'))
    File.write(File.join(app, 'scripts/deploy_notifications.py'), "raise SystemExit('branch code ran')\n")
    File.write(File.join(app, 'json.py'), "raise SystemExit('branch module ran')\n")
    context = { 'secrets.DISCORD_DEPLOY_WEBHOOK' => "#{url}/hook", 'vars.DISCORD_STAFF_TESTING_ROLE_ID' => '1168649373731790948',
                'github.token' => 'fixture', 'job.status' => 'success', 'github.event_name' => 'workflow_run',
                'github.event.workflow_run.pull_requests[0].number' => '496',
                'github.event.workflow_run.head_sha' => 'c' * 40, 'github.event.workflow_run.head_branch' => 'main',
                'github.sha' => 'd' * 40, 'github.ref_name' => 'main' }.merge(changes)
    log, status = run_step(step_named(dev_steps, 'Notify Discord'), context, env, app)
    check(status.success? && posted.length == 1, "notify step did not deliver:\n#{log}")
  end
  posted.first
ensure
  thread&.kill
  server&.close
end

notify_step = step_named(dev_steps, 'Notify Discord')
check(notify_step['if'] == 'always()' && notify_step['continue-on-error'] == true,
      'notification must always run and never decide the job result')
ran = { 'steps.sha.outputs.sha' => 'a' * 40, 'steps.sha.outputs.branch' => 'main', 'steps.sha.outputs.tip' => 'a' * 40,
        'steps.sha.outputs.superseded' => 'false', 'steps.deploy.outcome' => 'success',
        'steps.verify.outcome' => 'success', 'steps.smoke.outcome' => 'success' }
message = notify(dev_steps, ran)
check(message.dig('allowed_mentions', 'roles') == ['1168649373731790948'] && message['embeds'].length == 2,
      "verified rollout should request testing: #{message}")
skipped = ran.merge('job.status' => 'failure', 'steps.sha.outputs.superseded' => 'true', 'steps.sha.outputs.tip' => 'b' * 40,
                    'steps.deploy.outcome' => 'skipped', 'steps.verify.outcome' => 'skipped', 'steps.smoke.outcome' => 'skipped')
message = notify(dev_steps, skipped)
check(message['embeds'].first['title'].include?('superseded') && !message.key?('content'), "superseded message: #{message}")
message = notify(dev_steps, ran.merge('job.status' => 'failure', 'steps.verify.outcome' => 'failure', 'steps.smoke.outcome' => 'skipped'))
check(message['embeds'].first['title'].include?('failed') && !message.key?('content'), "verify failure message: #{message}")
# Failure before SHA resolution still names the commit and branch from the event.
none = ran.keys.map { |key| [key, ''] }.to_h.merge('job.status' => 'failure', 'steps.sha.outputs.sha' => '')
message = notify(dev_steps, none)
check(message['embeds'].first['description'].include?('c' * 7), "early failure message: #{message}")
puts 'PASS dev: notify step runs the preserved workflow helper with step outcomes wired in'

#!/usr/bin/env ruby
# Run with: ruby scripts/test-deploy-workflow-helper.rb
# Ruby standard library only; the dev steps also need bash, git, jq and python3.
# Exercise the actual workflow shell steps after checking out an older app commit,
# then the dev workflow's own gates with fake gh, gcloud, docker and webhook.
# The fakes show how the steps treat what a registry or Cloud Run might answer;
# they are not evidence of what those services do answer.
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

# `bash -e` is what Actions uses for a `run` step without `shell:`. No pipefail
# unless the step sets it.
def run_step(step, context, env, directory)
  step_env = (step['env'] || {}).map { |key, value| [key, render(value, context)] }.to_h
  Open3.capture2e(env.merge(step_env), 'bash', '-e', '-c',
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
    resolved = "fixture-value@sha256:#{'e' * 64}"
    values = { 'steps.sha.outputs.sha' => old_sha, 'steps.image.outputs.ref' => resolved }
    command = deploy.fetch('run').gsub(/\$\{\{\s*(.*?)\s*\}\}/) do
      values.fetch(Regexp.last_match(1).strip, 'fixture-value')
    end
    run!(env, command, app)
    args = File.readlines(env.fetch('DEPLOY_ARGS'), chomp: true)
    if name == 'deploy-web.yml'
      raise 'Deployment did not use requested historical image' unless args.include?("fixture-value:#{old_sha}")
    else
      check(args.each_cons(2).include?(['--image', resolved]), 'dev must deploy the resolved runtime image digest')
    end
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
         'Build image (linux/amd64)', 'Push image', 'Resolve runtime image', 'Deploy to dev Cloud Run service',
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
# The event's head_branch is main for every dev run, so prod goes by the title.
dev_title = lambda do |ci_branch, ref_name|
  render(dev.fetch('run-name'), 'github.event.workflow_run.head_branch' => ci_branch, 'github.ref_name' => ref_name)
end
# The group expression, evaluated by Ruby like job_runs?.
prod_group = lambda do |context|
  expression = prod.fetch('concurrency').fetch('group')[/\A\$\{\{(.*)\}\}\z/m, 1]
  expression = expression.tr("\n", ' ').sub(/format\('([^']*)\{0\}', github\.run_id\)/) { "'#{Regexp.last_match(1)}7'" }
  eval(expression.gsub(/github\.[a-z_.]+/) { |name| context.fetch(name).inspect }) # rubocop:disable Security/Eval
end
check(prod['concurrency']['cancel-in-progress'] == false, 'a running prod deploy must not be cancelled')
[
  ['main CI', dev_title.call('main', 'main'), true],
  ['dev dispatched from main', dev_title.call('', 'main'), true],
  ['feature branch CI', dev_title.call('feat/x', 'main'), false],
  ['branch named like main', dev_title.call('main-fix', 'main'), false],
  ['branch ending in main', dev_title.call('x/main', 'main'), false],
  ['title from before the run-name', 'Deploy Web to Cloud Run (Dev)', false]
].each do |label, title, from_main|
  %w[success failure skipped cancelled].each do |conclusion|
    context = base.merge('github.event.workflow_run.conclusion' => conclusion,
                         'github.event.workflow_run.display_title' => title)
    expected = from_main && conclusion == 'success'
    check(job_runs?(prod_job, context) == expected, "prod job condition wrong for #{label}, #{conclusion}")
    group = expected ? 'deploy-web-prod' : 'deploy-web-prod-skip-7'
    check(prod_group.call(context) == group, "prod concurrency group wrong for #{label}, #{conclusion}")
  end
end
dispatch = base.merge('github.event_name' => 'workflow_dispatch', 'github.event.workflow_run.conclusion' => '',
                      'github.event.workflow_run.display_title' => '')
check(job_runs?(prod_job, dispatch) && prod_group.call(dispatch) == 'deploy-web-prod', 'manual prod dispatch must queue')
puts 'PASS prod: only a successful dev deploy of main queues; other runs skip outside the deploy queue'
check(prod_job['environment'] == 'production', 'prod deploy must wait on the production environment approval')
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

# --- What is deployed and verified (#502) ------------------------------------

def digest(hex)
  "sha256:#{hex.ljust(64, '0')}"
end

APP = dev_job.fetch('env').fetch('REGISTRY')
APP_SHA = 'a' * 40
# The digests of the failed run of e3f1fc3: the pushed index, the image inside it
# that Cloud Run reported, BuildKit's attestation, and the image config.
ROOT_DIGEST = 'sha256:438ec7b4cb89ced0b2db20ff93148283ad13247bd032f572ccb49314128fe8ea'
CHILD = 'sha256:f2c215c494a4c3b8bebd06d4f7a8e0744bd100d4fb2d5848a39abec3b134c1a7'
ATTESTATION = 'sha256:c9a3f1cf2dbddd07d3dc24074cdc0564d1fbc8989e85e703d0229756ffcdb203'
CONFIG = 'sha256:2862f7430afa067271c65aeb830c70375ec753ad5be83d4cf84c3265caa334f0'
RUNTIME = "#{APP}@#{CHILD}"
OCI_INDEX = 'application/vnd.oci.image.index.v1+json'
OCI_IMAGE = 'application/vnd.oci.image.manifest.v1+json'
DOCKER_LIST = 'application/vnd.docker.distribution.manifest.list.v2+json'
DOCKER_IMAGE = 'application/vnd.docker.distribution.manifest.v2+json'

def entry(hex_digest, os: 'linux', arch: 'amd64', type: OCI_IMAGE, **platform)
  { 'mediaType' => type, 'digest' => hex_digest, 'size' => 1,
    'platform' => { 'architecture' => arch, 'os' => os }.merge(platform.transform_keys(&:to_s)) }
end

def attestation(os: 'unknown', arch: 'unknown')
  entry(ATTESTATION, os: os, arch: arch).merge(
    'annotations' => { 'vnd.docker.reference.type' => 'attestation-manifest', 'vnd.docker.reference.digest' => CHILD })
end

def index(*entries, type: OCI_INDEX)
  { 'schemaVersion' => 2, 'mediaType' => type, 'manifests' => entries }
end

def plain(config = CONFIG, type: OCI_IMAGE)
  { 'schemaVersion' => 2, 'mediaType' => type, 'config' => { 'digest' => config }, 'layers' => [] }
end

def pushed(tag, root = ROOT_DIGEST)
  "The push refers to repository [#{APP}]\nabc123: Pushed\n#{tag}: digest: #{root} size: 856\n"
end

BUILT = [{ 'Id' => CONFIG, 'Os' => 'linux', 'Architecture' => 'amd64' }].freeze
FULL_TRAFFIC = { 'revisionName' => 'r2', 'percent' => 100, 'latestRevision' => true }.freeze

def service_with(*traffic)
  { 'status' => { 'latestReadyRevisionName' => 'r2', 'traffic' => traffic } }
end

def revision(image, image_digest = image)
  detail = { 'spec' => { 'containers' => [{ 'image' => image }] }, 'status' => {} }
  detail['status']['imageDigest'] = image_digest unless image_digest == :absent
  detail
end

def write_fixture(path, value)
  File.write(path, value.is_a?(String) ? value : JSON.generate(value)) unless value.nil?
end

def fake_cloud(tmp)
  fake(tmp, 'gcloud', <<~'SH')
    printf '%s\n' "$*" >> "$FAKE/gcloud-calls"
    case "$1 $2 $3" in
      "run services describe") cat "$FAKE/service.json" ;;
      "run revisions describe") cat "$FAKE/revision-$4.json" ;;
      "run deploy "*) printf '%s\n' "$@" > "$FAKE/deploy-args" ;;
      *) echo "unexpected gcloud call: $*" >&2; exit 99 ;;
    esac
  SH
  # Only the SHA and dev tags can be pushed. The registry answers by digest from
  # the fixture; by tag it answers with whatever another workflow put there.
  fake(tmp, 'docker', <<~'SH')
    printf '%s\n' "$*" >> "$FAKE/docker-calls"
    case "$1 $2" in
      "push "*) tag="${2##*:}"; cat "$FAKE/push-$tag"; exit "$(cat "$FAKE/push-$tag.status")" ;;
      "buildx imagetools")
        [ "$3 $4" = "inspect --raw" ] || exit 99
        case "$5" in
          *@sha256:*) cat "$FAKE/manifest-${5##*@sha256:}" ;;
          *) cat "$FAKE/manifest-by-tag" ;;
        esac ;;
      "image inspect") cat "$FAKE/local.json" ;;
      *) echo "unexpected docker call: $*" >&2; exit 99 ;;
    esac
  SH
end

def outputs_of(file)
  File.readlines(file, chomp: true).map { |line| line.split('=', 2) }.to_h
end

IMAGE_STEPS = { 'Push image' => 'push', 'Resolve runtime image' => 'image',
                'Deploy to dev Cloud Run service' => 'deploy', 'Verify serving revision' => 'verify' }.freeze

# Run the real steps in order, passing each one's outputs on, and stop at the
# first failure as the job would.
def pipeline(dev_steps, manifest: index(entry(CHILD), attestation), pushes: {}, local: BUILT,
             served: revision(RUNTIME), traffic: [FULL_TRAFFIC])
  Dir.mktmpdir('pipeline') do |tmp|
    fake_cloud(tmp)
    FileUtils.cp(File.join(ROOT, 'scripts/cloud-run-deploy-retry.sh'), tmp)
    [APP_SHA, 'dev'].each do |tag|
      output, status = pushes.fetch(tag, [pushed(tag), 0])
      File.write(File.join(tmp, "push-#{tag}"), output)
      File.write(File.join(tmp, "push-#{tag}.status"), status.to_s)
    end
    write_fixture(File.join(tmp, "manifest-#{ROOT_DIGEST.split(':').last}"), manifest)
    write_fixture(File.join(tmp, 'manifest-by-tag'), index(entry(digest('bad'))))
    write_fixture(File.join(tmp, 'local.json'), local)
    write_fixture(File.join(tmp, 'service.json'), service_with(*traffic))
    write_fixture(File.join(tmp, 'revision-r2.json'), served)
    output_file = File.join(tmp, 'output')
    [output_file, File.join(tmp, 'docker-calls'), File.join(tmp, 'gcloud-calls')].each { |f| FileUtils.touch(f) }
    env = { 'PATH' => "#{tmp}:#{ENV.fetch('PATH')}", 'FAKE' => tmp, 'RUNNER_TEMP' => tmp,
            'GITHUB_OUTPUT' => output_file, 'REGISTRY' => APP }
    context = { 'env.REGISTRY' => APP, 'env.SERVICE_NAME' => 'svc', 'env.REGION' => 'region',
                'steps.sha.outputs.sha' => APP_SHA, 'steps.push.outputs.root' => '', 'steps.image.outputs.ref' => '' }
    result = { failed: nil, log: '' }
    IMAGE_STEPS.each do |name, id|
      File.write(output_file, '')
      log, status = run_step(step_named(dev_steps, name), context, env, tmp)
      result[:log] += log
      unless status.success?
        result[:failed] = name
        break
      end
      outputs_of(output_file).each { |key, value| context["steps.#{id}.outputs.#{key}"] = value }
    end
    deploy_args = File.join(tmp, 'deploy-args')
    result.merge(ref: context['steps.image.outputs.ref'],
                 deployed: File.exist?(deploy_args) ? File.readlines(deploy_args, chomp: true) : nil,
                 docker: File.readlines(File.join(tmp, 'docker-calls'), chomp: true))
  end
end

check(step_named(dev_steps, 'Push image')['id'] == 'push' && step_named(dev_steps, 'Resolve runtime image')['id'] == 'image',
      'dev image steps need the ids their outputs are read by')

# The registry's tags point somewhere else throughout: only digests are read.
run = pipeline(dev_steps)
check(run[:failed].nil?, "the pushed index with a different serving image digest must verify:\n#{run[:log]}")
check(run[:ref] == RUNTIME && run[:deployed].each_cons(2).include?(['--image', RUNTIME]),
      "dev must deploy the linux/amd64 image inside the pushed index: #{run[:deployed]}")
check(run[:docker].grep(/^buildx/) == ["buildx imagetools inspect --raw #{APP}@#{ROOT_DIGEST}"],
      "the registry must be read by the pushed digest only: #{run[:docker]}")
["Revision: r2", "Served image: #{RUNTIME}", "Expected image: #{RUNTIME}"].each do |line|
  check(run[:log].include?(line), "verification must log #{line.inspect}:\n#{run[:log]}")
end

{
  'Docker manifest list' => { manifest: index(entry(CHILD, type: DOCKER_IMAGE), type: DOCKER_LIST) },
  'other architectures and attestations' => { manifest: index(entry(digest('a1'), arch: 'arm64'), entry(CHILD),
                                                              entry(digest('a2'), os: 'windows'), attestation) },
  'attestation labelled linux/amd64' => { manifest: index(attestation(os: 'linux', arch: 'amd64'), entry(CHILD)) },
  'empty variant' => { manifest: index(entry(CHILD, variant: '')) },
  'imageDigest not reported' => { served: revision(RUNTIME, :absent) }
}.each do |label, fixture|
  run = pipeline(dev_steps, **fixture)
  check(run[:failed].nil? && run[:ref] == RUNTIME, "#{label} must verify #{RUNTIME}:\n#{run[:log]}")
end

[OCI_IMAGE, DOCKER_IMAGE].each do |type|
  run = pipeline(dev_steps, manifest: plain(type: type), served: revision("#{APP}@#{ROOT_DIGEST}"))
  check(run[:failed].nil? && run[:ref] == "#{APP}@#{ROOT_DIGEST}",
        "a plain manifest of the built image must deploy the pushed digest:\n#{run[:log]}")
end

both = ->(sha_output, dev_output = sha_output.sub(/^#{APP_SHA}:/, 'dev:')) { { APP_SHA => [sha_output, 0], 'dev' => [dev_output, 0] } }
{
  'first push fails after printing a digest' => { APP_SHA => [pushed(APP_SHA), 1] },
  'second push fails' => { 'dev' => ['denied', 1] },
  'no digest reported' => both.call("The push refers to repository [#{APP}]\n"),
  'two digest lines' => both.call(pushed(APP_SHA) + "#{APP_SHA}: digest: #{digest('b1')} size: 1\n",
                                  pushed('dev')),
  'short digest' => both.call("#{APP_SHA}: digest: sha256:438ec7 size: 856\n"),
  'overlong digest' => both.call(pushed(APP_SHA, "#{ROOT_DIGEST}0")),
  'uppercase digest' => both.call(pushed(APP_SHA, "sha256:#{'A' * 64}")),
  'two digests on one line' => both.call("#{APP_SHA}: digest: #{ROOT_DIGEST} digest: #{CHILD} size: 856\n",
                                         pushed('dev')),
  'digest reported for another tag' => { APP_SHA => [pushed('latest'), 0] },
  'tag only ending in the pushed tag' => { 'dev' => [pushed('old-dev'), 0] },
  'text after the digest line' => { 'dev' => [pushed('dev').chomp + " (cached)\n", 0] },
  'pushes report different digests' => { 'dev' => [pushed('dev', digest('b2')), 0] }
}.each do |label, pushes|
  run = pipeline(dev_steps, pushes: pushes)
  check(run[:failed] == 'Push image' && run[:deployed].nil?, "#{label}: must stop before deploying:\n#{run[:log]}")
end

{
  'registry read fails' => { manifest: nil },
  'empty response' => { manifest: '' },
  'not JSON' => { manifest: 'Name: something' },
  'two documents' => { manifest: JSON.generate(index(entry(CHILD))) * 2 },
  'not an object' => { manifest: '[]' },
  'schema 1' => { manifest: index(entry(CHILD)).merge('schemaVersion' => 1) },
  'no media type' => { manifest: index(entry(CHILD)).reject { |key, _| key == 'mediaType' } },
  'unknown media type' => { manifest: index(entry(CHILD), type: 'application/vnd.example+json') },
  'index without manifests' => { manifest: index.reject { |key, _| key == 'manifests' } },
  'empty index' => { manifest: index },
  'index with a config' => { manifest: index(entry(CHILD)).merge('config' => {}) },
  'only an attestation' => { manifest: index(attestation(os: 'linux', arch: 'amd64')) },
  'no linux/amd64 image' => { manifest: index(entry(CHILD, arch: 'arm64'), attestation) },
  'two linux/amd64 images' => { manifest: index(entry(CHILD), entry(digest('c1'))) },
  'plain and variant linux/amd64' => { manifest: index(entry(CHILD), entry(digest('c2'), variant: 'v3')) },
  'variant only' => { manifest: index(entry(CHILD, variant: 'v3')) },
  'null variant' => { manifest: index(entry(CHILD, variant: nil)) },
  'nested index' => { manifest: index(entry(CHILD, type: OCI_INDEX)) },
  'malformed image digest' => { manifest: index(entry('sha256:f2c215')) },
  'digest with a newline' => { manifest: index(entry("#{CHILD}\n")) },
  'malformed other entry' => { manifest: index(entry(CHILD), entry('latest', arch: 'arm64')) },
  'entry without a platform' => { manifest: index(entry(CHILD), entry(digest('c3')).reject { |key, _| key == 'platform' }) },
  'entry with bad annotations' => { manifest: index(entry(CHILD).merge('annotations' => 'x')) },
  'plain manifest of another image' => { manifest: plain(digest('d1')) },
  'plain manifest, containerd image ID' => { manifest: plain, local: [BUILT[0].merge('Id' => ROOT_DIGEST)] },
  'plain manifest, built for arm64' => { manifest: plain, local: [BUILT[0].merge('Architecture' => 'arm64')] },
  'plain manifest, built with a variant' => { manifest: plain, local: [BUILT[0].merge('Variant' => 'v3')] },
  'plain manifest, no local image' => { manifest: plain, local: [] },
  'plain manifest, local inspect fails' => { manifest: plain, local: nil },
  'plain manifest, malformed config' => { manifest: plain('sha256:28'), local: [BUILT[0].merge('Id' => 'sha256:28')] },
  'plain manifest without layers' => { manifest: plain.reject { |key, _| key == 'layers' } }
}.each do |label, fixture|
  run = pipeline(dev_steps, **fixture)
  check(run[:failed] == 'Resolve runtime image' && run[:deployed].nil?, "#{label}: must stop before deploying:\n#{run[:log]}")
end
puts 'PASS dev: deploys the linux/amd64 digest of this run\'s own push; anything ambiguous stops before deploy'

{
  'the pushed index digest instead of the image' => revision("#{APP}@#{ROOT_DIGEST}"),
  'a tag' => revision("#{APP}:#{APP_SHA}", :absent),
  'a tag with the right digest field' => revision("#{APP}:#{APP_SHA}", RUNTIME),
  'another image' => revision("#{APP}@#{digest('e1')}"),
  'another repository' => revision("elsewhere/app@#{CHILD}"),
  'imageDigest disagrees' => revision(RUNTIME, "#{APP}@#{digest('e2')}"),
  'imageDigest not a string' => revision(RUNTIME, 7),
  'no image' => { 'spec' => { 'containers' => [] }, 'status' => { 'imageDigest' => RUNTIME } },
  'malformed revision' => 'not json',
  'revision lookup fails' => nil
}.each do |label, served|
  run = pipeline(dev_steps, served: served)
  check(run[:failed] == 'Verify serving revision', "#{label}: verification must fail:\n#{run[:log]}")
end
run = pipeline(dev_steps, served: revision("#{APP}@#{digest('e1')}"))
["Revision: r2", "Served image: #{APP}@#{digest('e1')}", "Expected image: #{RUNTIME}"].each do |line|
  check(run[:log].include?(line), "a mismatch must log #{line.inspect}:\n#{run[:log]}")
end

def verify(step, service:, revisions:, image: RUNTIME)
  Dir.mktmpdir('verify') do |tmp|
    fake_cloud(tmp)
    write_fixture(File.join(tmp, 'service.json'), service)
    revisions.each { |name, detail| write_fixture(File.join(tmp, "revision-#{name}.json"), detail) }
    [File.join(tmp, 'gcloud-calls'), File.join(tmp, 'docker-calls')].each { |f| FileUtils.touch(f) }
    context = { 'env.SERVICE_NAME' => 'svc', 'env.REGION' => 'region', 'steps.image.outputs.ref' => image }
    log, status = run_step(step, context, { 'PATH' => "#{tmp}:#{ENV.fetch('PATH')}", 'FAKE' => tmp }, tmp)
    calls = File.readlines(File.join(tmp, 'gcloud-calls'))
    check(calls.all? { |c| c.match?(/^run (services|revisions) describe /) }, "verification must only read: #{calls}")
    check(File.size(File.join(tmp, 'docker-calls')).zero?, 'verification must not fall back to local image data')
    [status.success?, log]
  end
end

verify_step = step_named(dev_steps, 'Verify serving revision')
good = { 'r1' => revision("#{APP}@#{digest('01d')}"), 'r2' => revision(RUNTIME) }
{
  'new revision serving' => [{ service: service_with(FULL_TRAFFIC), revisions: good }, true],
  'LATEST without a name' => [{ service: service_with({ 'latestRevision' => true, 'percent' => 100 }), revisions: good }, true],
  'tagged zero-percent entry' => [{ service: service_with(FULL_TRAFFIC, { 'revisionName' => 'r1', 'tag' => 'x' }), revisions: good }, true],
  'traffic pinned to the old revision' => [{ service: service_with({ 'revisionName' => 'r1', 'percent' => 100 }), revisions: good }, false],
  'split traffic' => [{ service: service_with({ 'revisionName' => 'r2', 'percent' => 50 }, { 'revisionName' => 'r1', 'percent' => 50 }), revisions: good }, false],
  'partial traffic' => [{ service: service_with({ 'revisionName' => 'r2', 'percent' => 99 }), revisions: good }, false],
  'no traffic' => [{ service: service_with, revisions: good }, false],
  'service lookup fails' => [{ service: nil, revisions: good }, false],
  'empty service' => [{ service: '', revisions: good }, false],
  'malformed service' => [{ service: 'not json', revisions: good }, false],
  'no expected image' => [{ service: service_with(FULL_TRAFFIC), revisions: { 'r2' => revision('', :absent) }, image: '' }, false],
  'expected image is a tag' => [{ service: service_with(FULL_TRAFFIC), revisions: { 'r2' => revision("#{APP}:dev", :absent) }, image: "#{APP}:dev" }, false]
}.each do |label, (fixture, expected)|
  ok, log = verify(verify_step, **fixture)
  check(ok == expected, "serving verification wrong for #{label}:\n#{log}")
end
puts 'PASS dev: only one revision serving the exact expected digest passes verification, read only'

# The Notify step as written, from the preserved helper, after an old app checkout.
def notify(dev_steps, changes, requested = [])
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
      requested << path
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
        'steps.verify.outcome' => 'success', 'steps.smoke.outcome' => 'success', 'steps.image.outputs.ref' => RUNTIME }
message = notify(dev_steps, ran)
check(message.dig('allowed_mentions', 'roles') == ['1168649373731790948'] && message['embeds'].length == 2,
      "verified rollout should request testing: #{message}")
skipped = ran.merge('job.status' => 'failure', 'steps.sha.outputs.superseded' => 'true', 'steps.sha.outputs.tip' => 'b' * 40,
                    'steps.deploy.outcome' => 'skipped', 'steps.verify.outcome' => 'skipped', 'steps.smoke.outcome' => 'skipped')
message = notify(dev_steps, skipped)
check(message['embeds'].first['title'].include?('superseded') && !message.key?('content'), "superseded message: #{message}")
unverified = ran.merge('job.status' => 'failure', 'steps.verify.outcome' => 'failure', 'steps.smoke.outcome' => 'skipped')
unhealthy = ran.merge('job.status' => 'failure', 'steps.smoke.outcome' => 'failure')
{ unverified => ['NOT confirmed', 'was not confirmed'], unhealthy => ['image confirmed', 'health check did not pass'] }.each do |changes, phrases|
  requested = []
  message = notify(dev_steps, changes, requested)
  text = "#{message['embeds'].first['title']}\n#{message['embeds'].first['description']}"
  check(message.dig('allowed_mentions', 'roles') == ['1168649373731790948'] &&
        message['content'].to_s.start_with?('<@&1168649373731790948> please check dev web health') &&
        message['embeds'].length == 1 && phrases.all? { |phrase| text.include?(phrase) } && text.include?("`#{RUNTIME}`"),
        "unverified rollout should request a health check: #{message}")
  check(requested == ['/hook'], "a health check request must not read the testing queue: #{requested}")
end
message = notify(dev_steps, unverified.merge('job.status' => 'cancelled'))
check(message['embeds'].first['title'].include?('cancelled') && !message.key?('content'), "cancelled after deploy: #{message}")
message = notify(dev_steps, unverified.merge('steps.deploy.outcome' => 'failure', 'steps.verify.outcome' => 'skipped'))
check(message['embeds'].first['title'].include?('failed') && !message.key?('content'), "deploy failure message: #{message}")
# Failure before SHA resolution still names the commit and branch from the event.
none = ran.keys.map { |key| [key, ''] }.to_h.merge('job.status' => 'failure', 'steps.sha.outputs.sha' => '')
message = notify(dev_steps, none)
check(message['embeds'].first['description'].include?('c' * 7), "early failure message: #{message}")
puts 'PASS dev: notify step runs the preserved workflow helper with step outcomes wired in'

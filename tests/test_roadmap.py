"""Roadmap graph contracts: no product/CI conflation, false release state, or missing Issue."""
import copy
import json
import unittest

from scripts import roadmap

class RoadmapContractTests(unittest.TestCase):
    def setUp(self):
        # Synthetic invariant fixture. Do not freeze the actual roadmap's size,
        # lifecycle or priorities in a test: those are supposed to evolve.
        repo="ERerGB/SkillTrace"
        self.registry={
            "schema_version":1,"as_of":"2026-12-24","repository":repo,
            "stable_release":"v0.14.3","main_commit":"a"*40,"review_state":"fixture",
            "nodes":[],"edges":[],"issues":[],
            "layout":{"width":1580,"height":910,"hub":{"x":780,"y":360,"radius":62},
                      "hub_links":[],"value_colors":{"value":"#8fbaff"}},
        }
        def add(id,kind,life,priority,issue=None,research=None):
            audience="product" if kind in roadmap.PRODUCT_KINDS else "internal"
            evidence=[f"https://github.com/{repo}/issues/{issue or 1}"]
            if life=="released":
                evidence.append(f"https://github.com/{repo}/releases/tag/v0.14.3")
            if issue is not None:
                self.registry["issues"].append({"number":issue,"title":id,"url":evidence[0],"state":"open"})
            self.registry["nodes"].append({
                "id":id,"kind":kind,"audience":audience,"title":id,"label_zh":id,
                "canvas_label_zh":id,"summary":"synthetic fixture","detail_zh":"fixture",
                "lifecycle":life,"research_state":research,"priority":priority,
                "state_annotation_zh":None,"state_reason_zh":None if kind=="value" else "fixture",
                "primary_issues":[issue] if issue is not None else [],"related_prs":[],
                "evidence":evidence,"release_scope":"scoped_baseline" if life=="released" else None,
                "layout":{"x":150+len(self.registry["nodes"])*90,"y":200,"radius":22,"glyph":"·","annotation":""},
            })
        add("value","value",None,"not_applicable")
        add("identity","product_infrastructure","released","baseline",59)
        add("collect","product_infrastructure","planned","current_candidate",79)
        add("plugin","feature","implementing","current_candidate",35)
        add("discover","research",None,"watch",78,"researching")
        add("flags","product_infrastructure","implementing","ongoing")
        add("catalog","feature","released","deferred",40)
        self.node("catalog")["release_scope"]="historical_only"
        add("maintain","feature","planned","next_candidate",68)
        add("tests","delivery_infrastructure","implementing","ongoing",49)
        add("release","delivery_infrastructure","implementing","ongoing",5)
        self.registry["edges"]=[self.edge("identity","collect","dependency"),self.edge("tests","collect","validates")]
        roadmap.validate(self.registry)

    def node(self, node_id):
        return next(n for n in self.registry["nodes"] if n["id"] == node_id)

    def test_baseline_coverage_and_separation(self):
        roadmap.validate(self.registry)
        self.assertEqual({n["id"] for n in roadmap.select_nodes(self.registry,priority="current_candidate")},{"collect","plugin"})
        self.assertEqual(self.node("collect")["kind"],"product_infrastructure")
        self.assertEqual(self.node("collect")["lifecycle"],"planned")
        self.assertEqual(self.node("discover")["kind"],"research")
        self.assertIsNone(self.node("discover")["lifecycle"])
        self.assertEqual(self.node("flags")["lifecycle"],"implementing")
        self.assertEqual(self.node("catalog")["release_scope"],"historical_only")

    def test_schema_matches_registry(self):
        from jsonschema import Draft202012Validator
        schema=json.loads((roadmap.DEFAULT_REGISTRY.parent/"schema.json").read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(self.registry)
        Draft202012Validator(schema).validate(roadmap.load_registry())

    def test_internal_ci_is_not_product_runtime(self):
        result=roadmap.select_nodes(self.registry,audience="internal",kind="delivery_infrastructure",lifecycle="implementing")
        self.assertEqual({n["id"] for n in result},{"release","tests"})
        self.node("tests")["audience"]="product"
        with self.assertRaisesRegex(roadmap.RoadmapError,"incompatible audience"):
            roadmap.validate(self.registry)

    def test_research_cannot_get_feature_lifecycle(self):
        self.node("discover")["lifecycle"]="released"
        with self.assertRaisesRegex(roadmap.RoadmapError,"research/observation state required"):
            roadmap.validate(self.registry)

    def test_released_requires_release_evidence_not_pr(self):
        n=self.node("flags")
        n["lifecycle"]="released"
        n["release_scope"]="scoped_baseline"
        with self.assertRaisesRegex(roadmap.RoadmapError,"lacks published release"):
            roadmap.validate(self.registry)

    def test_withdrawal_requires_decision(self):
        n=self.node("maintain")
        n["lifecycle"]="withdrawn"
        n["priority"]="deferred"
        with self.assertRaisesRegex(roadmap.RoadmapError,"withdrawal requires"):
            roadmap.validate(self.registry)
        n["withdrawal_decision"]="https://github.com/ERerGB/SkillTrace/issues/68"
        roadmap.validate(self.registry)

    def test_one_primary_owner_per_issue(self):
        self.node("collect")["primary_issues"].append(59)
        with self.assertRaisesRegex(roadmap.RoadmapError,"more than one primary"):
            roadmap.validate(self.registry)

    def test_unmapped_issue_fails_and_closed_history_retained(self):
        n=self.node("collect")
        n["primary_issues"]=[]
        with self.assertRaisesRegex(roadmap.RoadmapError,"unmapped issue"):
            roadmap.validate(self.registry)
        n["primary_issues"]=[79]
        next(i for i in self.registry["issues"] if i["number"]==79)["state"]="closed"
        open_snapshot=[i for i in self.registry["issues"] if i["state"]=="open"]
        roadmap.validate(self.registry,open_snapshot)
        self.assertEqual(roadmap.select_nodes(self.registry,issue=79)[0]["id"],"collect")

    def test_live_snapshot_detects_new_and_stale_issues(self):
        snap=[{"number":i["number"]} for i in self.registry["issues"]]
        roadmap.validate(self.registry,snap)
        with self.assertRaisesRegex(roadmap.RoadmapError,"missing \\[999\\]"):
            roadmap.validate(self.registry,snap+[{"number":999}])
        with self.assertRaisesRegex(roadmap.RoadmapError,"stale open"):
            roadmap.validate(self.registry,snap[1:])

    def edge(self,a,b,kind,basis="proposed"):
        return {"from":a,"to":b,"type":kind,"basis":basis,"reason_zh":"fixture","show_by_default":False}

    def test_ci_relationship_not_runtime_dependency(self):
        self.registry["edges"].append(self.edge("tests","collect","dependency"))
        with self.assertRaisesRegex(roadmap.RoadmapError,"CI with a runtime dependency"):
            roadmap.validate(self.registry)

    def test_scale_relationship_is_product_infrastructure_to_value(self):
        self.registry["edges"].append(self.edge("collect","value","scales"))
        roadmap.validate(self.registry)
        self.assertIn('"type":"scales"', roadmap.render(self.registry))
        for source,target in (("tests","value"),("plugin","value"),("collect","maintain")):
            with self.subTest(source=source,target=target):
                self.registry["edges"][-1]=self.edge(source,target,"scales")
                with self.assertRaisesRegex(roadmap.RoadmapError,"scales must connect"):
                    roadmap.validate(self.registry)

    def test_direct_value_support_is_distinct_from_shared_infrastructure(self):
        for source in ("plugin","discover"):
            self.registry["edges"].append(self.edge(source,"value","supports"))
        roadmap.validate(self.registry)
        self.registry["edges"].append(self.edge("collect","value","supports"))
        with self.assertRaisesRegex(roadmap.RoadmapError,"direct value support"):
            roadmap.validate(self.registry)

    def test_validates_is_delivery_not_user_version_verification(self):
        self.registry["edges"].append(self.edge("identity","maintain","validates"))
        with self.assertRaisesRegex(roadmap.RoadmapError,"validates must connect delivery"):
            roadmap.validate(self.registry)

    def test_dag_only_for_dependencies(self):
        self.registry["edges"].append(self.edge("collect","identity","related"))
        roadmap.validate(self.registry)
        self.registry["edges"].append(self.edge("collect","identity","dependency"))
        with self.assertRaisesRegex(roadmap.RoadmapError,"hard dependency cycle"):
            roadmap.validate(self.registry)

    def test_documented_relationship_requires_evidence(self):
        self.registry["edges"].append(self.edge("collect","plugin","supports","verified"))
        with self.assertRaisesRegex(roadmap.RoadmapError,"edge evidence required"):
            roadmap.validate(self.registry)

    def test_duplicate_and_unknown_edge(self):
        self.registry["edges"].append(copy.deepcopy(self.registry["edges"][0]))
        with self.assertRaisesRegex(roadmap.RoadmapError,"duplicate edge"):
            roadmap.validate(self.registry)
        self.registry["edges"][-1]=self.edge("no-such-node","identity","related")
        with self.assertRaisesRegex(roadmap.RoadmapError,"invalid edge"):
            roadmap.validate(self.registry)

    def test_no_private_link_or_active_markup_in_generated_data(self):
        item=self.registry["issues"][0]
        item["title"]="</script><script>alert(1)</script>"
        html=roadmap.render(self.registry)
        self.assertNotIn("</script><script>alert(1)</script>",html)
        self.assertIn("\\u003c/script\\u003e",html)
        self.assertNotIn("app.notion.com",html)
        # The real registry must render too, even as its nodes and statuses evolve.
        self.assertIn("roadmap-data",roadmap.render(roadmap.load_registry()))
        self.assertEqual(html,roadmap.render(self.registry))

    def test_new_node_without_position_is_rendered(self):
        n=copy.deepcopy(self.node("collect"))
        n["id"]="newNode";n["primary_issues"]=[];n.pop("layout");n["title"]="New feature"
        self.registry["nodes"].append(n)
        prepared=roadmap.assign_layout(self.registry)
        position=prepared["nodes"][-1]["layout"]
        self.assertGreater(position["x"],self.registry["layout"]["width"])
        self.assertGreater(prepared["layout"]["width"],self.registry["layout"]["width"])
        self.assertIn('"id":"newNode"',roadmap.render(self.registry))
        self.assertNotIn("layout",n)

    def test_no_duplicate_id_or_missing_evidence(self):
        self.registry["nodes"].append(copy.deepcopy(self.node("collect")))
        with self.assertRaisesRegex(roadmap.RoadmapError,"duplicate node id"):
            roadmap.validate(self.registry)
        self.registry["nodes"].pop()
        self.node("collect")["evidence"]=[]
        with self.assertRaisesRegex(roadmap.RoadmapError,"missing or invalid evidence"):
            roadmap.validate(self.registry)

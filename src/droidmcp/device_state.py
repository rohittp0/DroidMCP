"""
Device state representation - adapted from droidbot/device_state.py.
Heavy deps removed: networkx, treelib, numpy, PIL, tools.
"""
import copy
import hashlib
import math
import re


class DeviceState(object):
    """
    The state of the current device.
    """

    def __init__(self, device, views, foreground_activity, activity_stack, background_services,
                 tag=None, screenshot_path=None):
        self.device = device
        self.foreground_activity = foreground_activity
        self.activity_stack = activity_stack if isinstance(activity_stack, list) else []
        self.background_services = background_services
        if tag is None:
            from datetime import datetime
            tag = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        self.tag = tag
        self.screenshot_path = screenshot_path
        self.views = self.__parse_views(views)
        self.bk_views = copy.deepcopy(self.views)

        # Build parent->children adjacency for tree traversal (replaces networkx)
        self._children_map = self._build_children_map()

        self.view_tree = {}
        self.__assemble_view_tree(self.view_tree, self.views)
        self.__generate_view_strs()
        self.state_str = self.__get_hashed_state_str()
        self.structure_str = self.__get_content_free_state_str()
        self.search_content = self.__get_search_content()
        self.possible_events = None
        self.width = device.get_width(refresh=True)
        self.height = device.get_height(refresh=False)

    @property
    def activity_short_name(self):
        return self.foreground_activity.split('.')[-1] if self.foreground_activity else ""

    def _build_children_map(self):
        """Build parent_id -> [child_ids] map. Replaces networkx DiGraph."""
        children_map = {}
        for view_id in range(len(self.views)):
            children = self.__safe_dict_get(self.views[view_id], 'children', [])
            if children:
                children_map[view_id] = list(children)
        return children_map

    def __get_hashed_state_str(self):
        state, _, _, _ = self.get_described_actions(remove_time_and_ip=True)
        return hashlib.sha256(state.encode()).hexdigest()

    def to_dict(self):
        return {
            'tag': self.tag,
            'state_str': self.state_str,
            'state_str_content_free': self.structure_str,
            'foreground_activity': self.foreground_activity,
            'activity_stack': self.activity_stack,
            'background_services': self.background_services,
            'width': self.width,
            'height': self.height,
            'views': self.views,
        }

    def __parse_views(self, raw_views):
        views = []
        if not raw_views or len(raw_views) == 0:
            return views
        for view_dict in raw_views:
            views.append(view_dict)
        return views

    def __assemble_view_tree(self, root_view, views):
        if not views:
            return
        if not len(self.view_tree):
            self.view_tree = copy.deepcopy(views[0])
            self.__assemble_view_tree(self.view_tree, views)
        else:
            children = list(enumerate(root_view.get("children", [])))
            if not len(children):
                return
            for i, j in children:
                if isinstance(j, int) and j < len(self.views):
                    root_view["children"][i] = copy.deepcopy(self.views[j])
                    self.__assemble_view_tree(root_view["children"][i], views)

    def __generate_view_strs(self):
        for view_dict in self.views:
            self.__get_view_str(view_dict)

    def __get_state_str_raw(self):
        view_signatures = set()
        for view in self.views:
            view_signature = DeviceState.__get_view_signature(view)
            if view_signature:
                view_signatures.add(view_signature)
        return "%s{%s}" % (self.foreground_activity, ",".join(sorted(view_signatures)))

    def __get_content_free_state_str(self):
        view_signatures = set()
        for view in self.views:
            view_signature = DeviceState.__get_content_free_view_signature(view)
            if view_signature:
                view_signatures.add(view_signature)
        state_str = "%s{%s}" % (self.foreground_activity, ",".join(sorted(view_signatures)))
        return hashlib.md5(state_str.encode('utf-8')).hexdigest()

    def __get_search_content(self):
        words = [",".join(self.__get_property_from_all_views("resource_id")),
                 ",".join(self.__get_property_from_all_views("text"))]
        return "\n".join(words)

    def __get_property_from_all_views(self, property_name):
        property_values = set()
        for view in self.views:
            property_value = DeviceState.__safe_dict_get(view, property_name, None)
            if property_value:
                property_values.add(property_value)
        return property_values

    def is_different_from(self, another_state):
        return self.state_str != another_state.state_str

    @staticmethod
    def __get_view_signature(view_dict):
        if 'signature' in view_dict:
            return view_dict['signature']
        view_text = DeviceState.__safe_dict_get(view_dict, 'text', "None")
        if view_text is None or len(view_text) > 50:
            view_text = "None"
        signature = "[class]%s[resource_id]%s[text]%s[%s,%s,%s]" % \
                    (DeviceState.__safe_dict_get(view_dict, 'class', "None"),
                     DeviceState.__safe_dict_get(view_dict, 'resource_id', "None"),
                     view_text,
                     DeviceState.__key_if_true(view_dict, 'enabled'),
                     DeviceState.__key_if_true(view_dict, 'checked'),
                     DeviceState.__key_if_true(view_dict, 'selected'))
        view_dict['signature'] = signature
        return signature

    @staticmethod
    def __get_content_free_view_signature(view_dict):
        if 'content_free_signature' in view_dict:
            return view_dict['content_free_signature']
        content_free_signature = "[class]%s[resource_id]%s" % \
                                 (DeviceState.__safe_dict_get(view_dict, 'class', "None"),
                                  DeviceState.__safe_dict_get(view_dict, 'resource_id', "None"))
        view_dict['content_free_signature'] = content_free_signature
        return content_free_signature

    def __get_view_str(self, view_dict):
        if 'view_str' in view_dict:
            return view_dict['view_str']
        view_signature = DeviceState.__get_view_signature(view_dict)
        parent_strs = []
        for parent_id in self.get_all_ancestors(view_dict):
            parent_strs.append(DeviceState.__get_view_signature(self.views[parent_id]))
        parent_strs.reverse()
        child_strs = []
        for child_id in self.get_all_children(view_dict):
            child_strs.append(DeviceState.__get_view_signature(self.views[child_id]))
        child_strs.sort()
        view_str = "Activity:%s\nSelf:%s\nParents:%s\nChildren:%s" % \
                   (self.foreground_activity, view_signature, "//".join(parent_strs), "||".join(child_strs))
        view_str = hashlib.md5(view_str.encode('utf-8')).hexdigest()
        view_dict['view_str'] = view_str
        return view_str

    @staticmethod
    def __key_if_true(view_dict, key):
        return key if (key in view_dict and view_dict[key]) else ""

    @staticmethod
    def __safe_dict_get(view_dict, key, default=None):
        return_itm = view_dict[key] if (key in view_dict) else default
        if return_itm is None:
            return_itm = ''
        return return_itm

    @staticmethod
    def get_view_center(view_dict):
        bounds = view_dict['bounds']
        return (bounds[0][0] + bounds[1][0]) / 2, (bounds[0][1] + bounds[1][1]) / 2

    @staticmethod
    def get_view_width(view_dict):
        bounds = view_dict['bounds']
        return int(math.fabs(bounds[0][0] - bounds[1][0]))

    @staticmethod
    def get_view_height(view_dict):
        bounds = view_dict['bounds']
        return int(math.fabs(bounds[0][1] - bounds[1][1]))

    def get_all_ancestors(self, view_dict):
        result = []
        parent_id = self.__safe_dict_get(view_dict, 'parent', -1)
        if isinstance(parent_id, int) and 0 <= parent_id < len(self.views):
            result.append(parent_id)
            result += self.get_all_ancestors(self.views[parent_id])
        return result

    def get_all_children(self, view_dict):
        children = self.__safe_dict_get(view_dict, 'children')
        if not children:
            return set()
        result = set(children)
        for child in list(children):
            result.update(self.get_all_children(self.views[child]))
        return result

    def _get_self_ancestors_property(self, view, key, default=None):
        all_views = [view] + [self.views[i] for i in self.get_all_ancestors(view)]
        for v in all_views:
            value = self.__safe_dict_get(v, key)
            if value:
                return value
        return default

    def _get_ancestor_id(self, view, key, default=None):
        if self.__safe_dict_get(view, key=key, default=False):
            return view['temp_id']
        all_views = [view] + [self.views[i] for i in self.get_all_ancestors(view)]
        for v in all_views:
            value = self.__safe_dict_get(v, key)
            if value:
                return v['temp_id']
        return default

    def _extract_all_children(self, id):
        """Replaces networkx nx.dfs_successors with simple recursive DFS."""
        if id is None:
            return []
        result = []
        children = self._children_map.get(id, [])
        for child_id in children:
            if child_id != id and child_id not in result:
                result.append(child_id)
                result.extend(self._extract_all_children(child_id))
        return result

    def _merge_textv2(self, children_ids, remove_time_and_ip=False, important_view_ids=None):
        if important_view_ids is None:
            important_view_ids = []
        texts, content_descriptions = [], []
        for childid in children_ids:
            if not self.__safe_dict_get(self.views[childid], 'visible') or \
                self.__safe_dict_get(self.views[childid], 'resource_id') in \
               ['android:id/navigationBarBackground', 'android:id/statusBarBackground']:
                continue
            text = self.__safe_dict_get(self.views[childid], 'text', default='')
            if len(text) > 50:
                text = text[:50]
            if remove_time_and_ip:
                text = self._remove_ip_and_date(text)
            if text != '':
                texts.append(text)
                important_view_ids.append([text, childid])
            content_description = self.__safe_dict_get(self.views[childid], 'content_description', default='')
            if len(content_description) > 50:
                content_description = content_description[:50]
            if remove_time_and_ip:
                content_description = self._remove_ip_and_date(content_description)
            if content_description != '':
                important_view_ids.append([content_description, childid])
                content_descriptions.append(content_description)
        merged_text = '<br>'.join(texts) if len(texts) > 0 else ''
        merged_desc = '<br>'.join(content_descriptions) if len(content_descriptions) > 0 else ''
        return merged_text, merged_desc, important_view_ids

    def _get_children_checked(self, children_ids):
        for childid in children_ids:
            if self.__safe_dict_get(self.views[childid], 'checked', default=False):
                return True
        return False

    def _remove_view_ids(self, views):
        removed_views = []
        for view_desc in views:
            view_desc_without_id = re.sub(r' id=\d+', '', view_desc)
            removed_views.append(view_desc_without_id)
        return removed_views

    def _remove_ip_and_date(self, string, remove_candidates=None):
        if not string:
            return string
        if not remove_candidates:
            remove_candidates = [
                'hr', 'min', 'sec',
                'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sept', 'Oct', 'Nov', 'Dec',
                'January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
                'September', 'October', 'November', 'December',
                'Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday',
                'Sun', 'Mon', 'Tues', 'Wed', 'Thur', 'Fri', 'Sat',
            ]
        for remove_candidate in remove_candidates:
            string = re.sub(remove_candidate, '', string)
        if ':' in string or '::' in string or '%' in string:
            string = ''
        return string

    def get_described_actions(self, prefix='', remove_time_and_ip=False,
                              merge_buttons=True, add_edit_box=True, add_check_box=True, add_pure_text=True):
        """
        Get a text description of current state - the core semantic HTML generator.
        Returns: (state_desc, available_actions, views_without_id, important_view_ids)
        """
        enabled_view_ids = []
        for view_dict in self.views:
            if self.__safe_dict_get(view_dict, 'visible') and \
                self.__safe_dict_get(view_dict, 'resource_id') not in \
               ['android:id/navigationBarBackground', 'android:id/statusBarBackground']:
                enabled_view_ids.append(view_dict['temp_id'])

        text_frame = "<p id=@ text='&'>#</p>"
        btn_frame = "<button id=@ text='&'>#</button>"
        checkbox_frame = "<checkbox id=@ checked=$ text='&'>#</checkbox>"
        input_frame = "<input id=@ text='&'>#</input>"

        view_descs = []
        available_actions = []
        removed_view_ids = []
        important_view_ids = []

        for view_id in enabled_view_ids:
            if view_id in removed_view_ids:
                continue
            view = self.views[view_id]
            clickable = self._get_self_ancestors_property(view, 'clickable')
            scrollable = self.__safe_dict_get(view, 'scrollable')
            checkable = self._get_self_ancestors_property(view, 'checkable')
            long_clickable = self._get_self_ancestors_property(view, 'long_clickable')
            editable = self.__safe_dict_get(view, 'editable')
            checked = self.__safe_dict_get(view, 'checked', default=False)
            selected = self.__safe_dict_get(view, 'selected', default=False)
            content_description = self.__safe_dict_get(view, 'content_description', default='')
            view_text = self.__safe_dict_get(view, 'text', default='')

            if not content_description and not view_text and not scrollable:
                continue

            if editable:
                view_desc = input_frame.replace('@', str(len(view_descs))).replace('#', view_text)
                if content_description:
                    view_desc = view_desc.replace('&', content_description)
                else:
                    view_desc = view_desc.replace(" text='&'", "")
                view_descs.append(view_desc)
                # Store view reference for element_id lookups
                available_actions.append({"type": "set_text", "view": view})
                important_view_ids.append([content_description + view_text, view_id])

            elif checkable:
                view_desc = checkbox_frame.replace('@', str(len(view_descs))).replace('#', view_text).replace('$', str(checked or selected))
                if content_description:
                    view_desc = view_desc.replace('&', content_description)
                else:
                    view_desc = view_desc.replace(" text='&'", "")
                view_descs.append(view_desc)
                if add_check_box:
                    available_actions.append({"type": "touch", "view": view})
                else:
                    available_actions.append(None)

            elif clickable:
                if merge_buttons:
                    clickable_ancestor_id = self._get_ancestor_id(view=view, key='clickable')
                    if not clickable_ancestor_id:
                        clickable_ancestor_id = self._get_ancestor_id(view=view, key='checkable')
                    clickable_children_ids = self._extract_all_children(id=clickable_ancestor_id)
                    if view_id not in clickable_children_ids:
                        clickable_children_ids.append(view_id)
                    view_text, content_description, important_view_ids = self._merge_textv2(
                        clickable_children_ids, remove_time_and_ip, important_view_ids)
                    checked = self._get_children_checked(clickable_children_ids)

                if not view_text and not content_description:
                    continue
                view_desc = btn_frame.replace('@', str(len(view_descs))).replace('#', view_text)
                if content_description:
                    view_desc = view_desc.replace('&', content_description)
                else:
                    view_desc = view_desc.replace(" text='&'", "")
                view_descs.append(view_desc)
                available_actions.append({"type": "touch", "view": view})

                if merge_buttons:
                    for clickable_child in clickable_children_ids:
                        if clickable_child in enabled_view_ids and clickable_child != view_id:
                            removed_view_ids.append(clickable_child)

            elif scrollable:
                continue

            else:
                if remove_time_and_ip:
                    view_text = self._remove_ip_and_date(view_text)
                    content_description = self._remove_ip_and_date(content_description)
                view_desc = text_frame.replace('@', str(len(view_descs))).replace('#', view_text)
                if content_description:
                    view_desc = view_desc.replace('&', content_description)
                else:
                    view_desc = view_desc.replace(" text='&'", "")
                view_descs.append(view_desc)
                important_view_ids.append([content_description + view_text, view_id])
                available_actions.append({"type": "touch", "view": view})

        view_descs.append(f"<button id={len(view_descs)}>go back</button>")
        available_actions.append({"type": "key", "key": "BACK"})

        state_desc = prefix
        state_desc += '\n'.join(view_descs)

        views_without_id = self._remove_view_ids(view_descs)
        return state_desc, available_actions, views_without_id, important_view_ids

    def get_scrollable_views(self):
        scrollable_views = []
        enabled_view_ids = []
        for view_dict in self.views:
            if self.__safe_dict_get(view_dict, 'visible') and \
                self.__safe_dict_get(view_dict, 'resource_id') not in \
               ['android:id/navigationBarBackground', 'android:id/statusBarBackground']:
                enabled_view_ids.append(view_dict['temp_id'])
        for view_id in enabled_view_ids:
            view = self.views[view_id]
            scrollable = self.__safe_dict_get(view, 'scrollable')
            clickable = self._get_self_ancestors_property(view, 'clickable')
            checkable = self._get_self_ancestors_property(view, 'checkable')
            long_clickable = self._get_self_ancestors_property(view, 'long_clickable')
            editable = self.__safe_dict_get(view, 'editable')
            if scrollable and not clickable and not checkable and not long_clickable and not editable:
                scrollable_views.append(view)
        return scrollable_views
